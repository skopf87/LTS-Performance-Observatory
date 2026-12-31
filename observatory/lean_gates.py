"""Read-only pinned Lean candidate applicability audit and mock correctness gates."""
import json, pathlib, re, subprocess, tempfile, urllib.request, urllib.error, sys, time, os
from .actual_preflight import PIN,ROOT

CANDIDATES={162891:('tools/check.sh','tests/test_check.py'),164271:('tools/batch_check.sh','tests/test_batch_slices.sh'),161905:('tools/batch_check.sh','tests/test_batch_prepare.sh'),329372:('.github/workflows/warm-lean-cache.yml',)}
def fetch(root,path,optional=False):
    target=root/path;target.parent.mkdir(parents=True,exist_ok=True)
    try:
        with urllib.request.urlopen(f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{PIN}/{path}',timeout=30) as r:data=r.read(8000001)
    except urllib.error.HTTPError as e:
        if e.code==404 and optional:return False
        raise
    if len(data)>8000000:raise ValueError('file cap')
    target.write_bytes(data)
    if path.endswith('.sh'):target.chmod(0o755)
    return True
def run(root,args,timeout=240):
    env={**os.environ,'GIT_ALLOW_PROTOCOL':'file','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
    t=time.perf_counter();r=subprocess.run(args,cwd=root,env=env,capture_output=True,text=True,timeout=timeout)
    return {'rc':r.returncode,'seconds':time.perf_counter()-t,'stdout':r.stdout[-16000:],'stderr':r.stderr[-16000:]}
def audit(pr):
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);run(p,['git','init','-q'])
        if pr==344302:
            paths=['tests/test_prereq_reuse.py','tools/prereq_store.py','tools/prereq_build.sh','tools/proof_checkout.py','tools/check.sh','tools/batch_check.sh','tools/oma_stage.lean','tools/oma_guard.lean','tools/lint.py','tools/batch_pr.sh','tools/site_batch.sh','.github/workflows/batch-check.yml','.github/workflows/batch-pr.yml']
            for path in paths:fetch(p,path)
            result=run(p,['python','-I','tests/test_prereq_reuse.py'],300)
            return {'pr':pr,'baseline':PIN,'evidence':'upstream_mock_correctness','merged':True,'test':result,'real_lean':False}
        patch=(ROOT/f'benchmarks/patches/{pr}.diff').read_text()
        sections=re.split(r'(?m)(?=^diff --git )',patch)
        selected=[]
        for path in CANDIDATES[pr]:
            matches=[s for s in sections if s.startswith('diff --git a/'+path+' b/'+path+'\n')]
            if len(matches)!=1:raise ValueError('missing selected patch')
            s=matches[0];selected.append(s);fetch(p,path,optional='\n--- /dev/null\n' in s)
        f=p/'candidate.diff';f.write_text(''.join(selected))
        result=run(p,['git','apply','--check',str(f)])
        row={'pr':pr,'baseline':PIN,'selected_paths':list(CANDIDATES[pr]),'evidence':'static_applicability','apply':result,'real_lean':False}
        if result['rc']:return row
        result=run(p,['git','apply',str(f)])
        row['applied']=result
        if result['rc']:return row
        row['syntax']={path:run(p,['bash','-n',path]) for path in CANDIDATES[pr] if path.endswith('.sh')}
        if pr in (164271,161905):
            if pr==161905:
                for path in ['tools/prooflen.py','tools/check.sh','tools/lint.py','tools/proof_checkout.py']:fetch(p,path)
            test='tests/test_batch_slices.sh' if pr==164271 else 'tests/test_batch_prepare.sh'
            row['test']=run(p,['bash',test]);row['evidence']='upstream_mock_correctness'
        return row
if __name__=='__main__':
    pr=int(sys.argv[1]);r=audit(pr);out=ROOT/'benchmarks'/f'lean-gate-{pr}.json';out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
    # A recorded conflict is a research outcome, not a workflow infrastructure failure.
