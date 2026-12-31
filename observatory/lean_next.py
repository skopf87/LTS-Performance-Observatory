"""Current upstream duplicate preparation and opt-in fetch slice prototype.
No production writes. Slicing measures the fetch function only, not worker throughput.
"""
import json, os, pathlib, re, subprocess, tempfile, time, sys, shutil
from .lean_gates import fetch
from .actual_preflight import PIN,ROOT
from .benchmarks import summarize
from .real_lean import body

def run(p,args,stdin=None,env=None):
    r=subprocess.run(args,cwd=p,input=stdin,capture_output=True,text=True,timeout=240,env=env)
    if r.returncode:raise RuntimeError(str(args)+': '+r.stderr[-4000:])
    return r.stdout
def save(name,r):
    r.update(baseline=PIN)
    (ROOT/'benchmarks'/f'lean-next-{name}.json').write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2),flush=True)
def duplicate(p,s):
    ws=p/'ws';ws.mkdir()
    run(ws,['git','init','-q','-b','main'])
    for n in ('tools','data','statements','reductions','proofs'):(ws/n).mkdir()
    fetch(ws,'tools/prooflen.py')
    (ws/'data/.keep').touch()
    for i in range(40000):
        (ws/('statements' if i%2 else 'reductions')/f'p{i}.lean').write_text('-- trusted fixture\n')
    proof=ws/'proofs/Old.p.lean'
    proof.write_text('theorem OMA.solution : True := by\n  trivial\n')
    git=['git','-c','user.name=Fixture','-c','user.email=f@x']
    run(ws,git+['add','-A']);run(ws,git+['commit','-qm','main'])
    main=run(ws,['git','rev-parse','HEAD']).strip()
    run(ws,git+['checkout','-qb','head'])
    proof.write_text('theorem OMA.solution : True := by\n  have h : True := trivial\n  exact h\n')
    run(ws,git+['commit','-qam','longer'])
    run(ws,git+['checkout','-q','main']);run(ws,git+['merge','--no-ff','--no-edit','head'])
    merge=run(ws,['git','rev-parse','HEAD']).strip()
    run(ws,git+['reset','--hard',main])
    bc=p/'bc';bc.mkdir()
    funcs='\n'.join(body(s,n) for n in ('judged_commit','prepare','stage_proposal','stage_lint_base','stage_submission'))
    # Old mechanism reconstructed as extra full hardlink staging before the current decision;
    # all verdict logic remains identical. No old checker claimed.
    script=p/'duplicate.sh';script.write_text('set -uo pipefail\n'+funcs+'\nWS=$1; BC=$2; M=$3; W=$4; mode=$5\nif [[ $mode == old ]]; then mkdir -p "$W-eager"; cp -al "$WS/tools" "$WS/data" "$WS/reductions" "$WS/statements" "$W-eager/"; fi\nprepare "$W" 1 "$M"; rc=$?; [[ $rc == 0 ]] || exit 1; cat "$W/verdict.json"\n')
    rows=[]
    for i in range(5):
        times={};outputs={}
        for mode in (('old','current') if i%2==0 else ('current','old')):
            w=p/f'work-{i}-{mode}';t=time.perf_counter()
            out=run(p,['bash',str(script),str(ws),str(bc),merge,str(w),mode]);times[mode]=time.perf_counter()-t
            outputs[mode]=json.loads(out)
            if (w/'root/tools').exists():raise RuntimeError('duplicate unexpectedly staged')
            shutil.rmtree(w)
            if pathlib.Path(str(w)+'-eager').exists():shutil.rmtree(str(w)+'-eager')
        if outputs['old']!=outputs['current'] or outputs['current']['verdict']!='rejected':raise RuntimeError('duplicate verdict mismatch')
        rows.append(times)
    save('duplicate',{'evidence':'actual_current_prepare_reconstructed_eager_baseline','catalog_files':40000,'rows':rows,'timings':summarize([(r['old'],r['current']) for r in rows]),'verdict':outputs['current'],'limitations':'One duplicate scenario; reconstructed extra eager copy, not original PR or full checker. Cleanup outside timing.'})
def slicing(p,s):
    original=body(s,'fetch_batch_refs')
    # Preserve ordering, timeout bounds, dynamic chunk size and named fallback.
    # Return remainder only at a chunk boundary, worker mode and explicit opt-in.
    candidate=original.replace('local offset spec','local offset spec started slice=0',1)
    marker='  for (( offset=0; offset<${#refs[@]}; offset+=chunk_size )); do'
    if candidate.count(marker)!=1:raise RuntimeError('upstream anchor changed')
    candidate=candidate.replace(marker,'  rm -f "$BC/refs.left"\n  started=$(date -u +%s)\n  if [[ $CMD == worker && ${BATCH_FETCH_SLICE:-0} =~ ^[0-9]+$ ]]; then slice=$((10#${BATCH_FETCH_SLICE:-0})); fi\n'+marker,1)
    marker='    chunk=("${refs[@]:offset:chunk_size}")'
    if candidate.count(marker)!=1:raise RuntimeError('chunk anchor changed')
    candidate=candidate.replace(marker,'    if (( slice > 0 && offset > 0 && $(date -u +%s) - started >= slice )); then echo "$(( ${#refs[@]} - offset ))" > "$BC/refs.left"; return 0; fi\n'+marker,1)
    (ROOT/'benchmarks/fetch-slice-candidate.sh').write_text(candidate+'\n')
    script=p/'slice.sh'
    pre=r'''
set -euo pipefail
BC=$1; WS=$BC; CMD=$2; BATCH_FETCH_SLICE=$3; BATCH_DEADLINE=100000
CLOCK=1000
date(){ echo "$CLOCK"; }
past_deadline(){ (( CLOCK >= BATCH_DEADLINE )); }
cut_secs(){ local left=$(( $1-CLOCK )); (( left > $2 )) && echo "$2" || echo "$left"; }
hf_dynamic(){ return 1; }
log(){ :; }
git(){ :; }
timeout(){ shift 3; shift; CLOCK=$((CLOCK+85)); printf '%s\n' "$@" | grep '^+' >> "$BC/fetched"; return 0; }
fetch_named(){ cat >/dev/null; return 0; }
'''
    # timeout invocation: -k 5 limit git ...; clock advances within the shell.
    tail='\nfetch_batch_refs\nprintf "%s %s\\n" "$CLOCK" "$(cat "$BC/refs.left" 2>/dev/null || echo 0)"\n'
    rows=[]
    for mode,fn,cmd,slice in [('baseline',original,'worker',0),('disabled',candidate,'worker',0),('slice',candidate,'worker',60),('census',candidate,'discover',60)]:
        bc=p/mode;bc.mkdir();(bc/'missing.txt').write_text(''.join(f'{i} {i+10000:040x} {i:040x}\n' for i in range(1,8001)))
        script.write_text(pre+fn+tail)
        clock,left=map(int,run(p,['bash',str(script),str(bc),cmd,str(slice)]).split())
        refs=(bc/'fetched').read_text().splitlines()
        rows.append({'mode':mode,'simulated_seconds':clock-1000,'fetched':len(refs),'left':left})
        if mode=='baseline':baseline=refs
        elif mode in ('disabled','census') and refs!=baseline:raise RuntimeError('non-opt-in fetch changed')
        elif mode=='slice' and (refs!=baseline[:400] or left!=7600):raise RuntimeError('slice mismatch')
    save('slicing',{'evidence':'adapted_actual_fetch_function_simulated_clock','rows':rows,'limitations':'85 simulated seconds per fetch chunk; no actual network timings or worker-loop integration. Candidate not production-ready.'})
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);fetch(p,'tools/batch_check.sh');s=(p/'tools/batch_check.sh').read_text()
        (duplicate if sys.argv[1]=='duplicate' else slicing)(p,s)
