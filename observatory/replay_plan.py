"""Build bounded replay plans from observed proof paths, not inferred target names."""
import hashlib,json,pathlib,re,sys,collections
from .actual_preflight import ROOT
STEP=re.compile(r'^proofs/(.+)\.R[0-9]{1,2}\.H[1-4]\.lean$')
def plan(snapshot):
    # Only known exact proof paths and definitive verdicts. Exclude conflicts,
    # duplicate revisions, and untyped batch events. Keep chronological order.
    checks=[];seen=set()
    conflicts={(r.get('pr'),r.get('head'),r.get('path')) for r in snapshot.get('revisions',[]) if r.get('conflict')}
    for e in sorted(snapshot.get('checks',[]),key=lambda e:(e['ts'],e.get('id',''))):
        p=e['payload'];path=p.get('path') or '';m=STEP.fullmatch(path)
        key=(p.get('pr'),p.get('head'),path)
        if not m or p.get('verdict') not in ('accepted','rejected') or not p.get('pr') or not re.fullmatch('[0-9a-f]{40}',p.get('head') or '') or key in seen or key in conflicts:continue
        seen.add(key);checks.append((e,m.group(1),path.rsplit('.H',1)[0]))
    # Fixed disjoint chronological blocks, selected deterministically by observed
    # reduction reuse: low, median, high. No selection on benchmark runtime.
    blocks=[checks[i:i+8] for i in range(0,len(checks)-7,8)]
    def score(b):return 8-len({x[2] for x in b})
    ranked=sorted(enumerate(blocks),key=lambda t:(score(t[1]),t[0]))
    result={'evidence':'observed_path_shape_replay_plan','snapshot_generated_at':snapshot.get('generated_at'),'eligible_revisions':len(checks),'candidate_blocks':len(blocks),'plans':{},'limitations':'Bounded public snapshot, selected exact reduction-proof paths only. Chronological eight-event blocks; low/median/high overlap selected, not population weighted. Controlled Lean content and synthetic receipts; not original proof execution or arrival-time replay.'}
    if len(ranked)<3:
        result['status']='blocked';result['reason']='fewer than three disjoint eligible eight-check blocks';return result
    for name,(idx,b) in zip(('low','median','high'),(ranked[0],ranked[len(ranked)//2],ranked[-1])):
        mapping={};groups=[];valid=[];events=[]
        for e,_,key in b:
            groups.append(mapping.setdefault(key,len(mapping)))
            valid.append(e['payload']['verdict']=='accepted')
            events.append({'ts':e['ts'],'pr':e['payload']['pr'],'head':e['payload']['head'],'path':e['payload']['path'],'verdict':e['payload']['verdict'],'source':e['source']})
        result['plans'][name]={'groups':groups,'valid':valid,'observed_repeated_reductions':score(b),'block_index':idx,'source_events':events}
    result['status']='completed';return result
def main():
    source=pathlib.Path(sys.argv[1]);raw=source.read_bytes();p=plan(json.loads(raw));p['snapshot_sha256']=hashlib.sha256(raw).hexdigest()
    out=ROOT/'benchmarks/replay-plan.json';out.write_text(json.dumps(p,indent=2));print(json.dumps(p,indent=2))
    return 0 if p['status']=='completed' else 1
if __name__=='__main__':sys.exit(main())
