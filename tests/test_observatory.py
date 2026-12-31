import datetime as dt
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from observatory.core import *
from observatory.collector import import_git, Client, Budget, collect_batch, collect_pr
ROOT=Path(__file__).resolve().parents[1]
H='1'*40; C='2'*40; PATH='proofs/example.lean'; T='2026-12-30T23:00:00Z'; SOURCE='https://github.com/lefttosolve2/open-math-agents/pull/1'

class CoreTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.db=connect(Path(self.tmp.name)/'test.sqlite')
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def event(self,verdict,ts=T,checker='batch',path=PATH,head=H,key=None):
        insert(self.db,'check',ts,{'pr':1,'head':head,'path':path,'verdict':verdict,'checker':checker,'phases':{'total':5}},SOURCE,key or [checker,ts,verdict,head])
    def publication(self,head=H,change='A',basis='github_pr_merge',key=None,ts='2026-12-30T23:01:00Z'):
        insert(self.db,'publication',ts,{'pr':1,'head':head,'commit':C,'path':PATH,'change':change,'timestamp_basis':basis},SOURCE,key or [C,PATH,basis])
    def test_seed_and_repeat(self):
        self.assertEqual(load_seed(self.db,ROOT/'data/pilot.json'),19);self.assertEqual(load_seed(self.db,ROOT/'data/pilot.json'),0)
        s=snapshot(self.db);self.assertEqual(s['summary']['verified_revisions'],3);self.assertEqual(s['summary']['proof_publications'],3);self.assertEqual(s['summary']['checker_seconds']['p50'],16.63);self.assertAlmostEqual(s['summary']['checker_seconds']['p95'],20.131);self.assertAlmostEqual(s['summary']['accept_to_merge_seconds']['p50'],219.217);self.assertEqual(s['scope']['coverage'],'partial');self.assertEqual(len(s['links']),3);self.assertEqual(len(s['ci_jobs']),13)
    def test_retry_dedup(self):
        self.event('accepted');self.event('accepted','2026-12-30T23:01:00Z','individual');self.event('fault','2026-12-30T23:02:00Z')
        self.assertEqual(snapshot(self.db)['summary']['verified_revisions'],1);self.assertEqual(len(snapshot(self.db)['checks']),3)
    def test_conflict_excluded(self):
        self.event('accepted');self.event('rejected','2026-12-30T23:01:00Z');s=snapshot(self.db)
        self.assertEqual(s['quality']['conflicting_revisions'],1);self.assertEqual(s['summary']['verified_revisions'],0);self.assertEqual(s['summary']['checked_revisions'],0)
    def test_fault_not_rejection(self):
        self.event('fault');self.assertEqual(snapshot(self.db)['summary']['checked_revisions'],0)
    def test_untyped_batch(self):
        self.event('accepted',path=None);self.assertEqual(snapshot(self.db)['summary']['verified_revisions'],0)
        insert(self.db,'path_evidence',T,{'pr':1,'head':H,'path':PATH},SOURCE,['proof-path',1,H,PATH]);self.assertEqual(snapshot(self.db)['summary']['verified_revisions'],1)
    def test_exact_head_link(self):
        self.event('accepted');self.publication(head='3'*40);self.assertEqual(len(snapshot(self.db)['links']),0)
    def test_merge_source_dedup(self):
        self.event('accepted');self.publication(change='M',basis='git_committer_time_proxy');self.publication(change='modified');s=snapshot(self.db)
        self.assertEqual(s['summary']['proof_publications'],1);self.assertEqual(s['publications'][0]['payload']['timestamp_basis'],'github_pr_merge');self.assertEqual(len(s['links']),1)
    def test_negative_merge_not_linked(self):
        self.event('accepted');self.publication(ts='2026-12-30T22:59:00Z');self.assertEqual(len(snapshot(self.db)['links']),0)
    def test_parser_real_excerpts(self):
        seed=json.loads((ROOT/'data/pilot.json').read_text());checks=[e for e in seed['events'] if e['category']=='check']
        for e in checks:
            p=e['payload'];got=parse_check_log((ROOT/'data/excerpts'/f"{p['job']}.log").read_text(),p['pr'],p['head'],p['job'],p['run'],p['attempt'],p['created_at']);self.assertEqual(got,e)
    def test_parser_ignores_shell_echo_and_no_verdict(self):
        log=f'{T} echo "accepted - fake"\n{T} echo check times: total=1\n{T} A\t{PATH}\n'
        e=parse_check_log(log,1,H,11,12,1);self.assertEqual(e['payload']['verdict'],'unknown');self.assertIsNone(e['payload']['phases'])
    def test_parser_ambiguous_path(self):
        log=f'{T} A\t{PATH}\n{T} A\tproofs/other.lean\n{T} accepted - ok\n';e=parse_check_log(log,1,H,11,12,1);self.assertIsNone(e['payload']['path'])
    def test_batch_schema_and_type(self):
        p,t=parse_batch_line(json.dumps({'pr':1,'head':H,'verdict':'accepted','t':1798671600,'kind':'open','problem':'example','checker':'remote'}));self.assertIsNone(p['path']);self.assertEqual(p['checker'],'remote');self.assertEqual(p['target_kind'],'open')
        with self.assertRaises(ValueError):parse_batch_line('{"pr":1,"head":"bad","verdict":"accepted","t":1}')
    def test_done_tsv(self):
        self.assertEqual(parse_done_tsv(f'1\t{H}\t100\t{PATH}\n2\t{H}\t100\tfailed\n3\t{H}\t100\t../../bad\n'),[(1,H,100,PATH)])
    def test_quantiles(self):
        self.assertIsNone(quantile([],.5));self.assertEqual(quantile([1,2,3],.5),2);self.assertAlmostEqual(quantile([1,2,3],.95),2.9);self.assertEqual(stats([None,-1,2])['n'],1)
    def test_timezone(self):
        self.assertEqual(instant('2026-12-31T00:00:00+01:00'),instant(T));self.assertRaises(ValueError,instant,'2026-12-30T23:00:00')
    def test_request_budget_no_network(self):
        with self.assertRaises(Budget):Client(0).get('/repos/lefttosolve2/open-math-agents/pulls/1')
    def test_api_scope(self):
        with self.assertRaises(ValueError):Client(1).get('/repos/other/project/pulls/1')
    def test_untrusted_batch_refused(self):
        class NoNetwork:
            def pages(self,*a,**kw):raise AssertionError('must not fetch')
        collect_batch(self.db,NoNetwork(),{'id':1,'path':'.github/workflows/batch-check.yml','head_branch':'attacker','event':'pull_request'})
        self.assertEqual(self.db.execute('SELECT status FROM imports').fetchone()[0],'unsupported')
    def test_partial_pr_files_refused(self):
        class Mock:
            def get(self,*a,**kw):return {'merged':True,'merged_at':T,'base':{'ref':'main'},'head':{'sha':H},'merge_commit_sha':C,'changed_files':2}
            def pages(self,*a,**kw):return iter([{'filename':PATH,'status':'added'}])
        with self.assertRaises(ValueError):collect_pr(self.db,Mock(),1)
        self.assertEqual(len(read_events(self.db)),0)
    def test_git_first_parent(self):
        r=Path(self.tmp.name)/'repo';r.mkdir();
        def git(*args):return subprocess.check_output(['git','-C',str(r),*args],stderr=subprocess.DEVNULL)
        git('init','-b','main');git('config','user.email','test@example.test');git('config','user.name','Test');(r/'README').write_text('test');git('add','.');git('commit','-m','initial');(r/'proofs').mkdir();(r/PATH).write_text('a');git('add','.');git('commit','-m','proof');(r/PATH).write_text('b');git('add','.');git('commit','-m','replacement');import_git(self.db,r,'main','2020-01-01T00:00:00Z','2035-01-01T00:00:00Z');s=snapshot(self.db);self.assertEqual(s['summary']['proof_publications'],2);self.assertEqual({e['payload']['change'] for e in s['publications']},{'A','M'})

if __name__=='__main__':unittest.main()
