"""Time the original local CI test suites at exact historical revisions.
Fetch only allowlisted source files. Execute without credentials or network in bwrap.
"""
import json,os,pathlib,subprocess,tempfile,time,sys,hashlib
from .merged_infra import ROWS,fetch
from .actual_preflight import ROOT
from .benchmarks import summarize
CASES={
331403:('tests/test_open_heads.sh',['tests/test_open_heads.sh','tools/batch_lib.sh','tools/site_batch.sh','tools/oma.sh'],'ok: shared open-batch heads'),
405176:('tests/test_site_purge.sh',['tests/test_site_purge.sh','tests/mock_purge_site.py','tools/site_batch.sh','tools/batch_lib.sh','tools/main_sync.py','tools/prooflen.py','tools/site_lane.sh'],'test_site_purge: all passed')
}
def main(pr):
    r={**ROWS[pr],'evidence':'exact_merged_revision_component','status':'blocked','metric':'original CI test suite runtime','rows':[]}
    script,files,marker=CASES[pr]
    try:
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);sources={}
            for mode in ('before','after'):
                sources[mode]={p:fetch(r[mode],p) for p in files}
            r['source_hashes']={m:{p:hashlib.sha256(b).hexdigest() for p,b in f.items()} for m,f in sources.items()}
            for i in range(2):
                row={}
                for mode in (('before','after') if i==0 else ('after','before')):
                    work=root/f'{i}-{mode}';work.mkdir()
                    for path,b in sources[mode].items():
                        p=work/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o755)
                    # Network namespace contains only loopback for the HTTP mock;
                    # minimal system mounts, no runner workspace, tokens or home.
                    args=['bwrap','--unshare-all','--die-with-parent','--new-session','--clearenv','--ro-bind','/usr','/usr','--ro-bind','/bin','/bin','--ro-bind','/lib','/lib','--ro-bind-try','/lib64','/lib64','--ro-bind','/etc','/etc','--dev','/dev','--proc','/proc','--tmpfs','/tmp','--dir','/home','--bind',str(work),'/work','--chdir','/work','--setenv','HOME','/home','--setenv','PATH','/usr/bin:/bin','--setenv','LANG','C.UTF-8','--setenv','GIT_ALLOW_PROTOCOL','file','--setenv','GIT_CONFIG_NOSYSTEM','1','--setenv','GIT_CONFIG_GLOBAL','/dev/null','bash',script]
                    start=time.perf_counter()
                    p=subprocess.run(args,capture_output=True,text=True,timeout=900,env={'PATH':'/usr/bin:/bin'})
                    row[mode]={'seconds':time.perf_counter()-start,'rc':p.returncode,'stdout_tail':p.stdout[-4000:],'stderr_tail':p.stderr[-4000:]}
                    if p.returncode or marker not in p.stdout:
                        r['failed_trial']={'pair':i,'mode':mode,**row[mode]};raise RuntimeError('original suite did not pass')
                r['rows'].append(row)
            r['timings']=summarize([(z['before']['seconds'],z['after']['seconds']) for z in r['rows']])
            r['correctness']='Both original suites reached their own success marker in each of two alternating pairs. Assertions changed by the PR, not identical test assertions.'
            r['limitations']='Measured CI suite execution only, not production worker speed or full CI critical path. Two pairs; network-isolated original tests against local mocks. Setup excluded.'
            r['status']='completed'
    except Exception as e:r['reason']=str(e)
    (ROOT/f'benchmarks/merged-{pr}.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2),flush=True)
    return int(r['status']!='completed')
if __name__=='__main__':sys.exit(main(int(sys.argv[1])))
