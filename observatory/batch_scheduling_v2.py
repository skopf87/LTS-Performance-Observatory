"""Phase 14 sensitivity replay, not an actual merger or production rate model."""
import argparse,csv,importlib.util,json,random,statistics
from collections import defaultdict
from pathlib import Path
from observatory.batch_scheduling import load

POLICIES=('upstream','smallest','hybrid30','hybrid50','hybrid70')
PROFILES=('flat','linear','heavy_tail')
def fixture(rows,seed,stale,profile):
    rng=random.Random(seed)
    universe=sorted({f for _,_,_,fs in rows for f in fs})
    main={f for f in universe if rng.random()<stale}
    durations={};blockers={}
    for p,a,t,fs in rows:
        n=len(fs); draw=rng.random(); tail=rng.random()
        durations[p]=20+({'flat':30+60*draw,'linear':n*(10+35*draw),'heavy_tail':n*(8+20*draw)+ (600 if tail<.05 else 0)}[profile])
        if rng.random()<.04:blockers[p]=1+int(rng.random()*7)
    return main,durations,blockers

def plan(rows,main,blockers,done,picker,shard,policy):
    local=[r for r in rows if r[0]%13==shard]
    prefix=sorted((r for r in local if r[0] in blockers and r[0] not in done),key=lambda r:(-blockers[r[0]],r[0]))
    # Preserve the global map even when replaying a single shard.
    held=[f'{f}\t{p}\t{a}\n' for p,a,t,fs in rows for f in fs]
    prefix_ids={r[0] for r in prefix}
    normal=[r for r in local if r[0] not in prefix_ids]
    encoded=[f'{p} {a} {t}\n' for p,a,t,fs in normal]
    ready={int(s.split()[0]) for s in picker(encoded,held,set(),main,0,13,shard,0,2)}
    priority=[r for r in normal if r[0] in ready]
    # The ordinary queue includes every row, including blockers.
    ranked=sorted(local,key=lambda r:(len(r[3]) or 10**9,r[2],r[0]))
    if policy=='smallest': ordinary=ranked
    else:ordinary=local
    extra=ranked if policy.startswith('hybrid') else []
    return prefix,priority,extra,ordinary

def replay(rows,initial_main,durations,blockers,picker,policy,shard=1,horizon=12000,pass_len=900):
    main=set(initial_main);remaining=list(rows);done=set();last={};finished=set()
    time=0.;useful=[];paths=0;attempts=0;stale_s=0.;large_s=0.;unknown=0;blocked=0;passes=0
    local=[r for r in rows if r[0]%13==shard]
    old={r[0] for r in local[:max(1,len(local)//10)]}
    while time<horizon and any(r[0]%13==shard for r in remaining):
        start=time;passes+=1;authors=set();ordinary=False;did=False;blk=0
        prefix,ready,extra,normal=plan(remaining,main,blockers,done,picker,shard,policy)
        share=int(policy[6:])/100 if policy.startswith('hybrid') else 0
        holders=defaultdict(list)
        for p,a,t,fs in remaining:
            for f in fs:holders[f].append((p,a))
        # Reserve a normal turn even if a priority job overruns its start window.
        order=[('block',r) for r in prefix]+[('ready',r) for r in ready]+[('small',r) for r in extra]+[('normal',r) for r in normal]
        for kind,(p,a,t,fs) in order:
            if time>=horizon:break
            if p in finished or a in authors or time-last.get(p,-1200)<1200:continue
            if kind=='block' and (blk>=4 or time-start>=pass_len*.5):continue
            if kind=='ready' and time-start>=pass_len*.7:continue
            if kind=='small' and time-start>=pass_len*share:continue
            if did and ordinary and time-start>=pass_len:break
            authors.add(a);last[p]=time;did=True;attempts+=1
            if kind=='block':blk+=1
            if kind=='normal':ordinary=True
            eligible=set()
            for f in fs:
                if f in main:continue
                if any(q<p and b!=a and q not in finished for q,b in holders[f]):continue
                eligible.add(f)
            # Do not silently drop remaining paths from partially blocked batches.
            if not fs:duration=20.;unknown+=1
            elif not eligible:duration=8+2*len(fs)
            else:duration=durations[p]
            elapsed=min(duration,horizon-time)
            if len(fs)>10:large_s+=elapsed
            if fs and all(f in main for f in fs):stale_s+=elapsed
            time+=elapsed
            if elapsed<duration:break
            if not fs:continue
            done.add(p)
            if eligible:
                main.update(eligible);paths+=len(eligible)
                if all(f in main for f in fs):useful.append((p,time));finished.add(p)
            elif all(f in main for f in fs):finished.add(p)
            else:blocked+=1
        remaining=[r for r in remaining if r[0] not in finished]
        if not did:time=min(horizon,time+1200)
        elif time<=start:raise AssertionError('no progress')
    completed={p for p,t in useful};waits=sorted(t for p,t in useful)
    # Restricted mean waiting, treating unfinished as horizon, avoids completed-only bias.
    waits_all=[dict(useful).get(p,horizon) for p,a,t,fs in local]
    return dict(useful=len(useful),files=paths,attempts=attempts,first_s=waits[0] if waits else None,
        completed_p95_s=waits[int(.95*(len(waits)-1))] if waits else None,
        restricted_mean_wait_s=statistics.mean(waits_all) if waits_all else None,
        oldest_served=len(old&completed),oldest_total=len(old),stale_s=stale_s,large_s=large_s,
        unknown_attempts=unknown,blocked_attempts=blocked,unfinished=len(local)-len(finished),
        useful_per_hour=len(useful)*3600/horizon)

def run(data,out):
    spec=importlib.util.spec_from_file_location('pinned_ready',data/'batch_ready.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    rows=[]
    # Entire queues retained for cross-shard filing priority. Two closely spaced
    # snapshots are sensitivity cases, not independent historical validation.
    for split in ('development','holdout'):
        d=data/split;queue=load((d/'queue').read_text(),(d/'paths').read_text())
        for seed in (range(3) if split=='development' else range(10,13)):
            for stale in (.1,.3,.6):
                for profile in PROFILES:
                    main,cost,blockers=fixture(queue,seed,stale,profile)
                    for policy in POLICIES:
                        result=replay(queue,main,cost,blockers,mod.pick,policy,shard=1 if split=='development' else 2)
                        rows.append(dict(split=split,seed=seed,stale=stale,profile=profile,policy=policy,**result))
    out.mkdir(parents=True,exist_ok=True)
    with (out/'trials.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    keys=('useful_per_hour','files','oldest_served','restricted_mean_wait_s','stale_s','large_s')
    summary=[]
    for split in ('development','holdout'):
        for profile in PROFILES:
            for policy in POLICIES:
                pairs=[]
                for x in rows:
                    if (x['split'],x['profile'],x['policy'])!=(split,profile,policy):continue
                    b=next(r for r in rows if (r['split'],r['seed'],r['stale'],r['profile'],r['policy'])==(split,x['seed'],x['stale'],profile,'upstream'))
                    pairs.append({k:x[k]-b[k] for k in keys})
                summary.append(dict(split=split,profile=profile,policy=policy,pairs=len(pairs),median_delta={k:statistics.median(p[k] for p in pairs) for k in keys},throughput_wins=sum(p['useful_per_hour']>0 for p in pairs),oldest_losses=sum(p['oldest_served']<0 for p in pairs)))
    (out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('data',type=Path);p.add_argument('out',type=Path);a=p.parse_args();run(a.data,a.out)
