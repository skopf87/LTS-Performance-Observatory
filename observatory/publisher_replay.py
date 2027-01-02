"""Trace-driven counterfactual landing simulator. No network or upstream writes."""
import argparse, csv, heapq, json, math, random, statistics
from collections import defaultdict, deque
from pathlib import Path

def observed(trace):
    events=[dict(e,shard=j['shard']) for j in trace['jobs'] for e in j['events']]
    start=min(e['t'] for e in events);end=max(e['t'] for e in events)
    refused=[e for e in events if e['type']=='refused']
    success=[e for e in events if e['type']=='group_result' and e['merged']==1]
    near=sum(any(f['shard']!=e['shard'] and abs(e['t']-f['t'])<=20 for f in refused+success) for e in refused if e['reason']=='main')
    arrivals=[];seen=set()
    for e in sorted(events,key=lambda e:e['t']):
        if e['type']=='checked' and e['pr'] not in seen:
            seen.add(e['pr']);arrivals.append((e['t']-start,e['shard'],e['pr']))
    return {'span_s':end-start,'jobs':len(trace['jobs']),'attempts':len(refused)+len(success),'success':len(success),'refused':len(refused),'main_refused':sum(e['reason']=='main' for e in refused),'near20':near,'checked_events':sum(e['type']=='checked' for e in events),'unique_checked':len(arrivals),'reported_members_success':sum(e['reported'] for e in success)},arrivals

def simulate(arrivals,horizon,architecture,seed,external_gap=93,service=30,group_size=8,wait=300,read_fail=0,write_fail=0,blackout=0,outage=0):
    """Fixed checked arrivals; atomic synthetic publication and event clock.
    External main moves are exogenous, not reconstructed from main_moved messages.
    All writers see the same 91 s floor from latest successful internal/external write.
    That assumption is deliberately exposed; service can cross an external move.
    """
    rng=random.Random(seed)
    q=[];seq=0
    def add(t,kind,w=None,p=None):
        nonlocal seq
        seq+=1;heapq.heappush(q,(t,seq,kind,w,p))
    queues=defaultdict(deque);active={};wake={};main=0;last_write=-91;next_free=0
    completed={};checks={p:t for t,s,p in arrivals}
    for t,s,p in arrivals:add(t,'arrival',s,p)
    if external_gap:
        t=rng.uniform(0,external_gap)
        while t<horizon:
            add(t,'external');t+=rng.expovariate(1/external_gap)
    if outage:add(horizon/2,'outage')
    stats=defaultdict(int);down_until=0
    def schedule(w,t):
        if w in active:return
        if w in wake and wake[w]<=t:return
        wake[w]=t;add(t,'start',w)
    def resume(w,t):
        if queues[w]:schedule(w,t)
    while q:
        t,_,kind,w,p=heapq.heappop(q)
        if t>horizon:break
        if kind=='external':main+=1;last_write=t;stats['external_writes']+=1;continue
        if kind=='outage':
            if architecture=='single':
                down_until=t+outage
                for worker,(members,version,started) in list(active.items()):
                    queues[worker].extendleft(reversed(members));del active[worker]
                    stats['recovered_members']+=len(members);resume(worker,down_until)
            continue
        if kind=='arrival':
            w=0 if architecture=='single' else w
            queues[w].append(p);resume(w,t);continue
        if kind=='start':
            if wake.get(w)!=t:continue
            del wake[w]
            if w in active or not queues[w]:continue
            if t<down_until:schedule(w,down_until);continue
            oldest=checks[queues[w][0]]
            if len(queues[w])<group_size and t<oldest+wait:
                schedule(w,oldest+wait);continue
            # Floor is evaluated BEFORE fresh read, avoiding deliberate stale plans.
            if t<last_write+91:schedule(w,last_write+91);continue
            stats['reads']+=1
            if t<blackout or rng.random()<read_fail:
                stats['read_refusals']+=1;schedule(w,t+60+rng.uniform(0,30));continue
            members=[queues[w].popleft() for i in range(min(group_size,len(queues[w])))]
            active[w]=(members,main,t)
            add(t+service,'push',w,t);continue
        if kind=='push':
            if w not in active or active[w][2]!=p:continue
            members,version,started=active.pop(w)
            stats['pushes']+=1
            if version!=main:
                stats['collisions']+=1
            elif t<blackout or rng.random()<write_fail:
                stats['write_refusals']+=1
            else:
                main+=1;last_write=t;stats['landings']+=1
                for pr in members:
                    if pr in completed:raise AssertionError('duplicate publication')
                    completed[pr]=t
                resume(w,t);continue
            queues[w].extendleft(reversed(members))
            schedule(w,t+10+rng.uniform(0,20))
    pending=sum(len(x) for x in queues.values())+sum(len(x[0]) for x in active.values())
    if pending+len(completed)!=sum(t<=horizon for t,s,p in arrivals):raise AssertionError('lost checked work')
    waits=sorted(t-checks[p] for p,t in completed.items())
    n=sum(t<=horizon for t,s,p in arrivals)
    restricted=sum(completed.get(p,horizon)-t for t,s,p in arrivals if t<=horizon)/max(n,1)
    return dict(architecture=architecture,seed=seed,external_gap=external_gap,service=service,group_size=group_size,wait=wait,read_fail=read_fail,write_fail=write_fail,blackout=blackout,outage=outage,arrived=n,published=len(completed),pending=pending,groups=stats['landings'],groups_hour=stats['landings']*3600/horizon,batches_hour=len(completed)*3600/horizon,reads=stats['reads'],pushes=stats['pushes'],collisions=stats['collisions'],read_refusals=stats['read_refusals'],write_refusals=stats['write_refusals'],external_writes=stats['external_writes'],recovered_members=stats['recovered_members'],p95_s=waits[math.ceil(.95*len(waits))-1] if waits else None,restricted_wait_s=restricted)

def run(trace,out):
    summary,arrivals=observed(trace)
    assert (summary['attempts'],summary['success'],summary['refused'],summary['main_refused'],summary['near20'])==(163,18,145,89,72)
    horizon=summary['span_s']
    # Pair scenarios and seed; test external rate, service, grouping and faults separately.
    cases=[('reference',93,30,8,300,0,0,0,0)]
    cases += [(f'external{g}',g,30,8,300,0,0,0,0) for g in (45,180)]
    cases += [(f'service{s}',93,s,8,300,0,0,0,0) for s in (10,60,120)]
    cases += [(f'group{g}',93,30,g,60,0,0,0,0) for g in (1,4,16)]
    cases += [(f'fault{int(f*100)}',93,30,8,300,f,f,0,0) for f in (.1,.3)]
    cases += [('blackout300',93,30,8,300,0,0,300,0),('publisher_outage300',93,30,8,300,0,0,0,300)]
    rows=[]
    for name,g,s,size,w,rf,wf,b,o in cases:
        for seed in range(20):
            for arch in ('distributed','single'):
                rows.append(dict(case=name,**simulate(arrivals,horizon,arch,seed,g,s,size,w,rf,wf,b,o)))
    out.mkdir(parents=True,exist_ok=True)
    (out/'observed.json').write_text(json.dumps(summary,indent=2))
    with (out/'trials.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    metrics=('published','pending','groups_hour','batches_hour','reads','pushes','collisions','restricted_wait_s')
    result=[]
    for name,*_ in cases:
        entry={'case':name}
        for arch in ('distributed','single'):
            subset=[r for r in rows if r['case']==name and r['architecture']==arch]
            entry[arch]={k:statistics.median(r[k] for r in subset) for k in metrics}
        result.append(entry)
    (out/'summary.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({'observed':summary,'results':result},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('trace',type=Path);p.add_argument('out',type=Path);a=p.parse_args();run(json.loads(a.trace.read_text()),a.out)
