"""Opt-in shadow graph: never replaces authoritative shallow routing."""
import argparse,json,os,pathlib,subprocess,tempfile,time,urllib.request
from .graph_diagnostic import command,fixture
from .actual_preflight import PIN,ROOT

def fetch_graph(root,origin,head,depth,complete=False,cap=64*1024*1024,timeout=60):
    # A separate candidate avoids mutating or unshallowing the authoritative graph.
    root.mkdir();command(['init','--bare','-q'],root)
    command(['config','remote.origin.url',origin],root)
    command(['config','remote.origin.promisor','true'],root)
    command(['config','remote.origin.partialclonefilter','tree:0'],root)
    args=['git','fetch','-q','--no-tags','--filter=tree:0']
    if not complete:args+=['--depth',str(depth)]
    env={**os.environ,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'file'}
    start=time.monotonic()
    with tempfile.TemporaryFile() as err:
        proc=subprocess.Popen(args+['origin',head],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=err,start_new_session=True)
        reason=None
        while proc.poll() is None:
            size=sum(p.stat().st_size for p in (root/'objects').rglob('*') if p.is_file())
            if size>cap or time.monotonic()-start>timeout:
                import signal
                os.killpg(proc.pid,signal.SIGKILL);reason='size_or_time_limit';break
            time.sleep(.025)
        rc=proc.wait()
    size=sum(p.stat().st_size for p in (root/'objects').rglob('*') if p.is_file())
    if rc or reason or size>cap:return {'ok':False,'reason':reason or ('size_limit' if size>cap else 'fetch_error'),'bytes':size}
    if complete:
        if command(['rev-parse','--is-shallow-repository'],root)[0].stdout.strip()!=b'false':return {'ok':False,'reason':'shallow'}
        r,_=command(['commit-graph','write','--stdin-commits'],root,(head+'\n').encode(),check=False)
        if r.returncode or not (root/'objects/info/commit-graph').is_file():return {'ok':False,'reason':'graph_missing'}
        r,_=command(['commit-graph','verify'],root,check=False)
        if r.returncode:return {'ok':False,'reason':'graph_invalid'}
    size=sum(p.stat().st_size for p in (root/'objects').rglob('*') if p.is_file())
    if size>cap:return {'ok':False,'reason':'size_limit','bytes':size}
    return {'ok':True,'bytes':size,'setup_s':time.monotonic()-start}

def router(script,mode,ws,graph,main,args=(),stdin=b''):
    env={**os.environ,'GIT_ALLOW_PROTOCOL':'file','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
    t=time.perf_counter()
    r=subprocess.run(['python','-I',str(script),mode,str(ws),str(graph),main,*args],input=stdin,capture_output=True,env=env,timeout=60)
    return (r.returncode,r.stdout),time.perf_counter()-t

def main():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);origin,main=fixture(p,3000)
        # small depth deliberately excludes an old parent; actual routing must reveal this.
        depth=1000
        ws=p/'ws';command(['clone','-q',origin.as_uri(),str(ws)],p)
        chain=command(['rev-list','--first-parent',main],ws)[0].stdout.decode().splitlines()
        script=p/'batch_heads.py'
        with urllib.request.urlopen(f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{PIN}/tools/batch_heads.py',timeout=30) as r:script.write_bytes(r.read(1000000))
        def make_head(parent,name):
            # Real Git trees and commits, no Lean execution.
            command(['checkout','-q','--detach',parent],ws)
            target=ws/'proofs'/f'{name}.lean';target.parent.mkdir(exist_ok=True);target.write_text('-- fixture\n')
            command(['add',str(target.relative_to(ws))],ws)
            command(['-c','user.name=Fixture','-c','user.email=f@x','commit','-qm',name],ws)
            return command(['rev-parse','HEAD'],ws)[0].stdout.decode().strip()
        heads=[make_head(chain[5],'recent'),make_head(chain[-2],'old')]
        baseline=p/'shallow.git';candidate=p/'complete.git'
        a=fetch_graph(baseline,origin.as_uri(),main,depth)
        b=fetch_graph(candidate,origin.as_uri(),main,depth,True)
        if not a['ok']:raise RuntimeError('baseline fetch failed')
        if not b['ok']:raise RuntimeError('unexpected candidate fetch failure '+str(b))
        rows=''.join(f'{i+1} {h}\n' for i,h in enumerate(heads)).encode()
        modes={}
        x,ta=router(script,'describe',ws,baseline,main,stdin=rows)
        y,tb=router(script,'describe',ws,candidate,main,stdin=rows)
        if x[0] or y[0]:raise RuntimeError('describe error')
        modes['describe']={'equal':x==y,'baseline':x[1].decode(),'candidate':y[1].decode(),'baseline_s':ta,'candidate_s':tb}
        for i,h in enumerate(heads):
            x,ta=router(script,'files',ws,baseline,main,(str(i+1),h))
            y,tb=router(script,'files',ws,candidate,main,(str(i+1),h))
            modes[f'files_{i+1}']={'equal':x==y,'baseline_rc':x[0],'candidate_rc':y[0],'baseline':x[1].decode(),'candidate':y[1].decode(),'baseline_s':ta,'candidate_s':tb}
        # Explicit fallback exercise: a deliberately tiny cap rejects the candidate.
        fail=fetch_graph(p/'limited.git',origin.as_uri(),main,depth,True,cap=1)
        if fail['ok']:raise RuntimeError('limit fallback not triggered')
        if not modes['files_1']['equal']:raise RuntimeError('recent route mismatch')
        # Authority stays shallow even if a shadow comparison disagrees.
        report={'baseline':PIN,'evidence':'actual_upstream_routing_shadow_fixture','shallow':a,'complete':b,'modes':modes,'fallback_exercised':not fail['ok'],'fallback_reason':fail['reason'],'authoritative':'shallow','promotion_allowed':all(v['equal'] for v in modes.values()),'limitations':'Local 3000-commit fixture; actual describe and files only, merges and production history not tested. Size cap is polled on disk, not a hard wire-byte limit.'}
        out=ROOT/'benchmarks'/'graph-routing-shadow.json';out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
