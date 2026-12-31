"""Fixed workload scaling lane; one independently provisioned GitHub runner."""
import json,os,time,pathlib,subprocess,sys
from .worker_lean import main
from .actual_preflight import ROOT
def run():
    lane=int(os.environ['OBS_LANE']);n=int(os.environ['OBS_PARALLELISM']);arm=os.environ['OBS_ARM']
    if lane not in range(4) or n not in (1,2,4) or arm not in ('baseline','both'):raise ValueError('bad lane')
    name=('unrelated','mixed','shared','shared')[lane]
    start=time.time()
    # Existing verified worker harness; single arm, single eight-check workload.
    rc=main(name,True,scaling_arm=arm)
    end=time.time()
    p=ROOT/f'benchmarks/pipeline-{name}.json'
    r=json.loads(p.read_text())
    out={'evidence':'isolated_github_runner_lane','status':r['status'],'parallelism':n,'arm':arm,'lane':lane,'scenario':name,'start_epoch':start,'end_epoch':end,'harness_wall_s':end-start,'summary':r.get('summary',{}).get(arm,{}),'rows':r['rows'],'receipt_batches':r.get('receipt_batches',[]),'reason':r.get('reason'),'cpu_count':os.cpu_count(),'runner_os':os.getenv('RUNNER_OS'),'limitations':'Separate hosted runner, independent store; harness elapsed includes fixture setup, excludes runner provisioning and dependency installation.'}
    (ROOT/'benchmarks/scaling-lane.json').write_text(json.dumps(out,indent=2))
    print(json.dumps({k:v for k,v in out.items() if k not in ('rows','receipt_batches')},indent=2))
    return rc
if __name__=='__main__':sys.exit(run())
