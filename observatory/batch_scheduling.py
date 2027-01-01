"""Local batch scheduling replay. Actual queue hints, synthetic service/main states."""
import argparse, csv, hashlib, importlib.util, json, random, statistics, sys
from collections import defaultdict, Counter
from pathlib import Path
from dataclasses import dataclass
@dataclass(frozen=True)
class Batch:
    pr:int
    author:str
    files:tuple
    cost:float
    blockers:int=0

def load(queue,paths):
    hints=defaultdict(set)
    for line in paths.splitlines():
        p,_,f=line.partition('\t')
        if p.isdigit() and f.startswith(('proofs/','reductions/','statements/')) and f.endswith('.lean'):hints[int(p)].add(f)
    rows=[]
    for line in queue.splitlines():
        p,author,created=line.split(maxsplit=2)
        rows.append((int(p),author.lower(),created,tuple(sorted(hints[int(p)]))))
    if len({r[0] for r in rows})!=len(rows):raise ValueError('duplicate queue PR')
    return rows

def fixture(rows,seed,stale,shard=1):
    rng=random.Random(seed)
    universe=sorted({f for _,_,_,fs in rows for f in fs})
    main={f for f in universe if rng.random()<stale}
    out=[]
    for pr,author,_,fs in rows:
        # Draw on all rows, preserving paired scenarios across policies.
        cost=8+sum(rng.uniform(8,45) for _ in fs)
        blockers=rng.randrange(1,8) if rng.random()<.04 else 0
        if pr%13==shard:out.append(Batch(pr,author,fs,cost,blockers))
    return out,main

def candidates(batches,main,picker):
    rows=[f'{b.pr} {b.author} 2026-01-01T00:00:00Z\n' for b in batches]
    held=[f'{f}\t{b.pr}\t{b.author}\n' for b in batches for f in b.files]
    return {int(s.split()[0]) for s in picker(rows,held,set(),main,0,1,0,0,2)}

def simulate(batches,main,policy,picker,horizon=12000,pass_len=900):
    # Model one shard, one author/pass, 20-minute retry, 4 blocker cap,
    # 50% blocker and 70% ready start windows, ordinary turn protected.
    main=set(main);remaining=list(batches);time=0;attempts=0;useful=[];finished=set();waste=0;new=0;first=None;last={};block_done=set();passes=0;unknown=0;large=0;stale_time=0
    while remaining and time<horizon:
        passes+=1;start=time;authors=set();ordinary=False;block_count=0;did=False
        # All paths stay subject to original filing priority across authors.
        holders=defaultdict(list)
        for b in remaining:
            for f in b.files:holders[f].append((b.pr,b.author))
        ready=candidates(remaining,main,picker) if policy!='fifo' else set()
        blockers=sorted((b for b in remaining if b.blockers and b.pr not in block_done),key=lambda b:(-b.blockers,b.pr)) if policy!='fifo' else []
        normal=list(remaining)
        if policy=='smallest':normal.sort(key=lambda b:(len(b.files) or 10**9,b.pr))
        if policy=='adaptive':
            # Prioritize only actual ready candidates; leave ordinary order intact.
            ready_order=sorted((b for b in remaining if b.pr in ready),key=lambda b:(-len(set(b.files)-main)/max(b.cost,1),b.pr))
        else:ready_order=[b for b in remaining if b.pr in ready]
        ordered=[('block',b) for b in blockers]+[('ready',b) for b in ready_order]+[('normal',b) for b in normal]
        for kind,b in ordered:
            if b.pr in finished or b.author in authors or time-last.get(b.pr,-1200)<1200:continue
            if kind=='block' and (block_count>=4 or time-start>=pass_len*.5):continue
            if kind=='ready' and time-start>=pass_len*.7:continue
            if did and ordinary and time-start>=pass_len:break
            if time>=horizon:break
            authors.add(b.author);last[b.pr]=time;did=True;attempts+=1
            if kind=='block':block_count+=1
            if kind=='normal':ordinary=True
            if not b.files:duration=20;unknown+=1
            else:
                eligible={f for f in b.files if f not in main and not any(p<b.pr and a!=b.author for p,a in holders[f])}
                if not eligible:duration=8+len(b.files)*2
                else:duration=b.cost
                if len(b.files)>10:large+=duration
            end=time+duration
            if end>horizon:time=horizon;break
            time=end
            if not b.files:continue # Unknown hints are not proof of stale work.
            block_done.add(b.pr)
            if eligible:
                if first is None:first=time
                main.update(eligible);new+=len(eligible);useful.append((b.pr,time))
                finished.add(b.pr)
            elif all(f in main for f in b.files):
                waste+=duration;stale_time+=duration;finished.add(b.pr)
            else:waste+=duration # blocked, retry later
        remaining=[b for b in remaining if b.pr not in finished]
        if not did:time=min(horizon,time+1200)
        elif time==start:raise AssertionError('no progress')
    waits=sorted(t for _,t in useful)
    old={b.pr for b in batches[:max(1,len(batches)//10)]}
    return dict(useful=len(useful),files=new,attempts=attempts,first_s=first,wait_p95_s=waits[int(.95*(len(waits)-1))] if waits else None,oldest_served=len(old & {p for p,_ in useful}),oldest_total=len(old),stale_s=round(stale_time,3),waste_s=round(waste,3),large_s=round(large,3),unknown_attempts=unknown,unfinished=len(remaining),passes=passes,useful_per_hour=len(useful)*3600/horizon)

def run(data,source,out):
    spec=importlib.util.spec_from_file_location('pinned_ready',source);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    rows=[]
    for tag in ('development','holdout'):
        d=data/tag
        raw=load((d/'queue').read_text(),(d/'paths').read_text())
        # Disjoint PR parity across snapshots prevents same-PR reuse in evaluation.
        raw=[x for x in raw if x[0]%2==(0 if tag=='development' else 1)]
        for seed in (range(5,10) if tag=='holdout' else range(5)):
            for stale in (.1,.3,.6):
                batches,main=fixture(raw,seed,stale)
                for policy in ('fifo','upstream','smallest','adaptive'):
                    result=simulate(batches,main,policy,mod.pick)
                    rows.append(dict(split=tag,seed=seed,stale=stale,policy=policy,queue=len(batches),**result))
    out.mkdir(parents=True,exist_ok=True)
    with (out/'trials.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summary=[]
    for split in ('development','holdout'):
        for stale in (.1,.3,.6):
            for policy in ('fifo','upstream','smallest','adaptive'):
                group=[r for r in rows if r['split']==split and r['stale']==stale and r['policy']==policy]
                summary.append(dict(split=split,stale=stale,policy=policy,**{k:statistics.median(r[k] for r in group if r[k] is not None) for k in ('useful','files','useful_per_hour','attempts','first_s','wait_p95_s','oldest_served','stale_s','waste_s','large_s') if any(r[k] is not None for r in group)}))
    (out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('data',type=Path);p.add_argument('source',type=Path);p.add_argument('out',type=Path);a=p.parse_args();run(a.data,a.source,a.out)
