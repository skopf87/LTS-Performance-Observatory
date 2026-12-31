"""Historical evidence and archive-adapter integration regressions."""
import io,json,tempfile,unittest,zipfile,os
from pathlib import Path
from observatory.core import *
from observatory.collector import REPO,import_batch_zip,collect_batch
ROOT=Path(__file__).resolve().parents[1]
MANIFEST=json.loads((ROOT/'data/history/archive_manifest.json').read_text())

def fixture(m):
    z=io.BytesIO()
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED) as a:
        for f,name in [(f"{m['artifact']}.jsonl",'verdicts.jsonl'),(f"{m['artifact']}.tsv",'done.tsv')]:a.writestr(name,(ROOT/'data/history'/f).read_bytes())
    return z.getvalue()

def metadata(m):
    run={'id':m['run'],'path':m['path'],'head_branch':m['head_branch'],'event':m['event'],'repository':{'full_name':m['repo']},'head_repository':{'full_name':m['head_repo']}}
    artifact={'id':m['artifact'],'name':m['name'],'created_at':m['created_at'],'workflow_run':{'id':m['run']},'size_in_bytes':m['compressed_bytes'],'expired':False}
    return run,artifact

class HistoricalTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.db=connect(Path(self.tmp.name)/'test.sqlite')
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def test_24_hour_replay(self):
        n=load_seed(self.db,ROOT/'data/history.json');self.assertEqual(n,2141);self.assertEqual(load_seed(self.db,ROOT/'data/history.json'),0)
        s=snapshot(self.db);self.assertEqual(s['scope']['coverage'],'partial');self.assertEqual(len(s['batch_archives']),14)
        day=lambda x:bool(x and x.startswith('2026-12-30'))
        batch=[e for e in s['checks'] if day(e['ts']) and e['payload']['checker']=='batch'];self.assertEqual(len(batch),1554)
        self.assertEqual(sum(e['payload']['verdict']=='accepted' for e in batch),1024)
        self.assertEqual(sum(not e['payload'].get('path') for e in batch),1016)
        self.assertEqual(sum(day(r['accepted_at']) for r in s['revisions']),537)
        self.assertEqual(sum(day(e['ts']) for e in s['publications']),14)
        self.assertEqual(len([r for r in s['hourly_coverage'] if day(r['hour'])]),24)
        self.assertTrue(all(not r['complete'] for r in s['hourly_coverage']))
        self.assertEqual(len(s['links']),13)
    def test_archive_adapter_replay_and_overlaps(self):
        for m in MANIFEST:
            r,a=metadata(m); raw=fixture(m); import_batch_zip(self.db,raw,r,a,since='2026-12-30T00:00:00Z',until='2026-12-31T00:00:00Z')
        s=snapshot(self.db);self.assertEqual(len(s['checks']),1554)
        self.assertEqual(len(s['batch_archives']),14)
        r,a=metadata(MANIFEST[0]);self.assertEqual(import_batch_zip(self.db,fixture(MANIFEST[0]),r,a,since='2026-12-30T00:00:00Z',until='2026-12-31T00:00:00Z')['new_events'],0)
    def test_wrong_archive_run(self):
        m=MANIFEST[0];r,a=metadata(m);a['workflow_run']['id']=r['id']+1
        with self.assertRaisesRegex(ValueError,'identity mismatch'):import_batch_zip(self.db,fixture(m),r,a)
        self.assertEqual(len(read_events(self.db)),0)
    def test_untrusted_run_rejected_by_importer(self):
        m=MANIFEST[0];r,a=metadata(m);r['head_repository']['full_name']='attacker/repo'
        with self.assertRaisesRegex(ValueError,'untrusted'):import_batch_zip(self.db,fixture(m),r,a)
    def test_bad_zip_atomic(self):
        m=MANIFEST[0];r,a=metadata(m);z=io.BytesIO()
        with zipfile.ZipFile(z,'w') as f:f.writestr('verdicts.jsonl',(ROOT/'data/history'/f"{m['artifact']}.jsonl").read_bytes()+b'\nnot-json')
        with self.assertRaises(ValueError):import_batch_zip(self.db,z.getvalue(),r,a)
        self.assertEqual(len(read_events(self.db)),0)
    def test_large_census_adapter_uses_higher_cap(self):
        m=MANIFEST[0];r,a=metadata(m); calls=[];raw=fixture(m)
        class Replay:
            def pages(self,*args,**kwargs):return iter([a])
            def get(self,*args,**kwargs):calls.append(kwargs);return raw
        collect_batch(self.db,Replay(),r)
        self.assertEqual(calls[0]['limit'],40*1024*1024)
        self.assertTrue(done(self.db,f"artifact:{a['id']}"))
        self.assertEqual(len(snapshot(self.db)['checks']),m['record_count'])
    def test_window_does_not_mark_full_archive_complete(self):
        m=MANIFEST[0];r,a=metadata(m);import_batch_zip(self.db,fixture(m),r,a,since='2026-12-30T00:00:00Z',until='2026-12-31T00:00:00Z')
        self.assertFalse(done(self.db,f"artifact:{a['id']}"))
    def test_replay_actual_download_when_available(self):
        source=os.getenv('LTS_REAL_CENSUS_ZIP')
        if not source:self.skipTest('Set LTS_REAL_CENSUS_ZIP to a downloaded original archive')
        raw=Path(source).read_bytes(); digest=hashlib.sha256(raw).hexdigest();m=next(x for x in MANIFEST if x['sha256']==digest);r,a=metadata(m)
        self.assertGreater(len(raw),16*1024*1024)
        first=import_batch_zip(self.db,raw,r,a);self.assertEqual(first['rows'],m['record_count'])
        self.assertEqual(first['meta']['sha256'],m['sha256']);self.assertEqual(import_batch_zip(self.db,raw,r,a)['new_events'],0)

if __name__=='__main__':unittest.main()
