"""Validate all scaling lanes and compute observed fixed-workload makespan."""
import json,math,pathlib,sys
from .benchmarks import quantile
def summarize(rows):
    index={}
    for r in rows:
        k=(r['parallelism'],r['arm'],r['lane'])
        if k in index:raise ValueError('duplicate lane')
        index[k]=r
    expected={(n,a,l) for n in (1,2,4) for a in ('baseline','both') for l in range(4)}
    if set(index)!=expected:raise ValueError('incomplete matrix')
    out=[]
    for l in range(4):
        ref=None
        for n in (1,2,4):
            for a in ('baseline','both'):
                r=index[n,a,l]
                if r['status']!='completed' or len(r['rows'])!=8 or len(r['receipt_batches'])!=1 or r['summary']['accepted']!=6:raise ValueError('incomplete or failed lane')
                if not r['end_epoch']>r['start_epoch']:raise ValueError('invalid interval')
                sig=([(z['index'],z['group'],z['proof_path'],z['accepted'],z['rc'],z['axioms']) for z in r['rows']],[(z['decisions_sha256'],z['receipts_sha256'],z['tree']) for z in r['receipt_batches']])
                if ref is None:ref=sig
                if sig!=ref:raise ValueError('cross-arm or cross-concurrency correctness mismatch')
    for n in (1,2,4):
        for a in ('baseline','both'):
            lanes=[index[n,a,l] for l in range(4)]
            start=min(r['start_epoch'] for r in lanes);end=max(r['end_epoch'] for r in lanes)
            span=end-start;busy=sum(r['harness_wall_s'] for r in lanes)
            events=sorted([(r['start_epoch'],1) for r in lanes]+[(r['end_epoch'],-1) for r in lanes])
            active=peak=0
            for _,delta in events:active+=delta;peak=max(peak,active)
            if peak>n:raise ValueError('observed concurrency exceeds cap; clock skew or scheduling anomaly')
            checks=[z['total_s'] for r in lanes for z in r['rows']]
            out.append({'parallelism':n,'arm':a,'makespan_s':span,'runner_harness_seconds':busy,'observed_peak_active':peak,'accepted':24,'checks':32,'fixture_accepted_per_hour':86400/span,'runner_minutes_per_accepted':busy/60/24,'check_p50_s':quantile(checks,.5),'check_p95_s':quantile(checks,.95),'built_modules':sum(r['summary']['built_modules'] for r in lanes),'reused_modules':sum(r['summary']['reused_modules'] for r in lanes),'cpu_counts':[r['cpu_count'] for r in lanes]})
    for r in out:
        b=next(x for x in out if x['parallelism']==1 and x['arm']==r['arm'])
        r['speedup_vs_one']=b['makespan_s']/r['makespan_s']
        r['efficiency_vs_cap']=r['speedup_vs_one']/r['parallelism']
    return {'evidence':'isolated_hosted_runner_scaling_fixture','status':'completed','pr':[407911,407913,344302],'summary':out,'correctness':'All 24 lanes matched expected Lean verdicts and cross-arm receipt fingerprints, identical fixed workload per concurrency and arm.','limitations':'One matrix per configuration, independent hosted runners and independent caches. Makespan spans first harness start to last harness end and includes scheduling gaps, not initial queue or dependency provisioning. Runner seconds are harness time, not billed minutes. Host clocks and hardware differ; not same-host contention or production throughput.'}
if __name__=='__main__':
    root=pathlib.Path(sys.argv[1]);files=sorted(root.glob('scaling-*/scaling-lane.json'))
    result=summarize([json.loads(p.read_text()) for p in files])
    pathlib.Path('benchmarks/scaling-summary.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
