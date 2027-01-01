"""Bounded retention for Phase 9 artifacts only, never benchmark or Pages data."""
import datetime as dt,json,os,subprocess
from collections import defaultdict
NAMES={'telemetry-state','telemetry-public'}
PINNED_PUBLIC={53128407832} # Phase 8.8 reproducibility; expires naturally.
def plan(runs,artifacts,current):
    # Only verified successful main collector runs plus the current run whose
    # collect job succeeded. Preserve three complete pairs, plus one state per
    # UTC day for the last seven calendar days. Never delete on incomplete input.
    by=defaultdict(dict)
    eligible={r['databaseId']:r for r in runs if r['conclusion']=='success' or r['databaseId']==current}
    for a in artifacts:
        rid=a['workflow_run']['id']
        if rid not in eligible or a['name'] not in NAMES or a['expired']:continue
        if a['name'] in by[rid]:raise ValueError('duplicate telemetry artifact')
        by[rid][a['name']]=a
    if set(by[current])!=NAMES:raise ValueError('current artifact pair missing; refusing deletion')
    ordered=sorted(by,key=lambda rid:(eligible[rid]['createdAt'],rid),reverse=True)
    complete=[rid for rid in ordered if set(by[rid])==NAMES]
    keep={a['id'] for rid in complete[:3] for a in by[rid].values()}
    keep.update(a['id'] for a in by[current].values())
    today=dt.datetime.now(dt.timezone.utc).date()
    cutoff=today-dt.timedelta(days=6)
    daily={}
    for rid in ordered:
        day=dt.date.fromisoformat(eligible[rid]['createdAt'][:10])
        if cutoff<=day<=today and 'telemetry-state' in by[rid]:daily.setdefault(day,by[rid]['telemetry-state']['id'])
        if rid in PINNED_PUBLIC and 'telemetry-public' in by[rid]:keep.add(by[rid]['telemetry-public']['id'])
    keep.update(daily.values())
    candidates=[a for rid in ordered for a in by[rid].values() if a['id'] not in keep]
    return candidates,keep
def gh(*args):
    return subprocess.check_output(['gh',*args],text=True,timeout=120)
def main():
    repo=os.environ['GITHUB_REPOSITORY'];current=int(os.environ['GITHUB_RUN_ID'])
    if repo!='skopf87/LTS-Performance-Observatory':raise ValueError('unexpected repository')
    runs=json.loads(gh('run','list','--workflow','phase9.yml','--branch','main','--limit','200','--json','databaseId,conclusion,createdAt'))
    if current not in {r['databaseId'] for r in runs}:raise ValueError('current run absent')
    # Enumerate repository artifacts once; filter by exact run IDs and names.
    pages=json.loads(gh('api','--paginate','--slurp',f'repos/{repo}/actions/artifacts?per_page=100'))
    artifacts=[a for page in pages for a in page['artifacts']]
    # If old collector runs exceed listing bound, they expire naturally; never
    # guess ownership. Only exact verified IDs can be deleted.
    delete,keep=plan(runs,artifacts,current)
    print(json.dumps({'keep_ids':sorted(keep),'delete_count':len(delete),'delete_bytes':sum(a['size_in_bytes'] for a in delete)},indent=2),flush=True)
    for a in delete:
        gh('api','--method','DELETE',f'repos/{repo}/actions/artifacts/{a["id"]}')
    print('Telemetry retention complete',flush=True)
if __name__=='__main__':main()
