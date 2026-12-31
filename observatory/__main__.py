import argparse,json,sys,hashlib
from pathlib import Path
from .core import connect,load_seed,snapshot
from .collector import collect,collect_pr,Client,import_git,import_batch_zip
ROOT=Path(__file__).resolve().parent.parent

def main():
    p=argparse.ArgumentParser(description='Read-only LTS performance observatory');p.add_argument('--db',default=str(ROOT/'data/observatory.sqlite'));s=p.add_subparsers(dest='command',required=True)
    s.add_parser('init');q=s.add_parser('seed');q.add_argument('--file',default=str(ROOT/'data/history.json'))
    q=s.add_parser('collect');q.add_argument('--since',required=True);q.add_argument('--until',required=True);q.add_argument('--max-requests',type=int,default=80);q.add_argument('--workflow',action='append',choices=['check-proof','batch-check','test'])
    q=s.add_parser('collect-pr');q.add_argument('pr',type=int,nargs='+');q.add_argument('--max-requests',type=int,default=80)
    q=s.add_parser('import-git');q.add_argument('--repo-dir',required=True);q.add_argument('--ref',default='origin/main');q.add_argument('--since',required=True);q.add_argument('--until',required=True);q.add_argument('--max-commits',type=int,default=10000)
    q=s.add_parser('import-batch-zip');q.add_argument('--archive',required=True);q.add_argument('--manifest',required=True);q.add_argument('--artifact',type=int,required=True)
    q=s.add_parser('export');q.add_argument('--output',default=str(ROOT/'dashboard/index.html'));q.add_argument('--json',default=str(ROOT/'dashboard/snapshot.json'))
    a=p.parse_args();db=connect(a.db)
    if a.command=='init':print('Database initialized')
    elif a.command=='seed':print(f'{load_seed(db,a.file)} new source observations')
    elif a.command=='collect':print(f'{collect(db,a.since,a.until,a.max_requests,a.workflow or ["check-proof","batch-check"])} GitHub API calls; inspect import status')
    elif a.command=='collect-pr':
        c=Client(a.max_requests)
        for n in a.pr:collect_pr(db,c,n)
        print(f'{c.calls} GitHub API calls')
    elif a.command=='import-git':print(f'{import_git(db,a.repo_dir,a.ref,a.since,a.until,a.max_commits)} commits scanned')
    elif a.command=='import-batch-zip':
        rows=json.loads(Path(a.manifest).read_text());m=next(x for x in rows if x['artifact']==a.artifact);raw=Path(a.archive).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=m['sha256']:raise ValueError('archive digest mismatch')
        run={'id':m['run'],'path':m['path'],'head_branch':m['head_branch'],'event':m['event'],'repository':{'full_name':m['repo']},'head_repository':{'full_name':m['head_repo']}}
        artifact={'id':m['artifact'],'name':m['name'],'created_at':m['created_at'],'workflow_run':{'id':m['run']}}
        print(json.dumps(import_batch_zip(db,raw,run,artifact)))
    elif a.command=='export':
        snap=snapshot(db); raw=json.dumps(snap,ensure_ascii=False,allow_nan=False);j=Path(a.json);j.parent.mkdir(parents=True,exist_ok=True);j.write_text(json.dumps(snap,ensure_ascii=False,indent=2));template=(ROOT/'dashboard/template.html').read_text();o=Path(a.output);o.parent.mkdir(parents=True,exist_ok=True);o.write_text(template.replace('/*__SNAPSHOT__*/null',raw.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')));print(f'Exported {o}; {len(snap["checks"])} check observations, {len(snap["publications"])} publication observations')
    db.close()
if __name__=='__main__':main()
