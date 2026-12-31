"""Actual receipt history and combined patch benchmarks, local Git only."""
import json, pathlib, subprocess, tempfile, time, urllib.request, os, sys, hashlib
from .actual_preflight import PIN,ROOT
from .actual_code import receipt
from .benchmarks import summarize

def run(args,cwd,**kw):
    env={**os.environ,'GIT_ALLOW_PROTOCOL':'file','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
    r=subprocess.run(args,cwd=cwd,env=env,capture_output=True,timeout=240,**kw)
    if r.returncode:raise RuntimeError(f'{args}: {r.stderr.decode(errors="replace")[-4000:]}')
    return r.stdout
def download(p,path):
    dest=p/path;dest.parent.mkdir(parents=True,exist_ok=True)
    with urllib.request.urlopen(f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{PIN}/{path}',timeout=30) as r:raw=r.read(8000001)
    if len(raw)>8000000:raise ValueError('file cap')
    dest.write_bytes(raw)
def apply(p,n):
    run(['git','apply','--check',str(ROOT/f'benchmarks/patches/{n}.diff')],p)
    run(['git','apply',str(ROOT/f'benchmarks/patches/{n}.diff')],p)
def history(s):
    start=s.index('site_commits "$START" > "$BC/site-commits"',s.index('claim_held() {'))
    return s[start:s.index('# same_receipt <index>',start)]
def stats(rows):
    return {k:summarize([(r['base'],r[k]) for r in rows]) for k in rows[0] if k!='base'}
def site():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);variants={}
        for name,patches in [('base',[]),('history',[407913]),('filter',[407911]),('combined',[407913,407911])]:
            v=p/name;v.mkdir();run(['git','init','-q'],v)
            for path in ('tools/site_batch.sh','tests/test_site_batch.sh'):download(v,path)
            for n in patches:apply(v,n)
            variants[name]=(v/'tools/site_batch.sh').read_text()
        origin=p/'origin';origin.mkdir();run(['git','init','-q'],origin)
        stream=[]
        for i in range(1,2501):
            msg=f'[site] landing {i}\n\n'+''.join(f'Receipt: {21*(i-1)+j} proofs/p{21*(i-1)+j}.lean alice\n' for j in range(1,22))+'not a receipt\n'
            stream.extend([f'commit refs/heads/main',f'mark :{i}',f'committer Fixture <f@x> {1700000000+i} +0000',f'data {len(msg.encode())}',msg])
            if i>1:stream.append(f'from :{i-1}')
            stream.append('')
        stream.append('done')
        run(['git','fast-import','--quiet'],origin,input=('\n'.join(stream)+'\n').encode())
        commits=run(['git','rev-list','main'],origin).decode().splitlines()
        approved=p/'approved';approved.write_text(''.join(f'@{c} claim{i},other\n' for i,c in enumerate(commits)))
        setup=r'''
set -eo pipefail
BC=$1; START=main; N=200; SPLIT=none
G=(git -C "$2")
site_commits(){ cat "$APPROVED"; }
APPROVED=$3
die(){ printf '%s\n' "$1" >&2; exit 5; }; log(){ :; }
declare -a SEQ PATHS HANDLE VERDICT LANDED_AT REASON KIND STATUS
for ((i=0;i<N;i++)); do SEQ[i]=$((i+1)); PATHS[i]="proofs/p$((i+1)).lean"; HANDLE[i]=alice; VERDICT[i]=""; done
same_receipt(){ [[ $2 == "${PATHS[$1]}" && $3 == "${HANDLE[$1]}" ]]; }
claim_held(){ return 0; }; changed_in(){ return 0; }; on_tree(){ return 0; }
'''
        tail='\nfor ((i=0;i<N;i++)); do printf "%s %s %s\\n" "${SEQ[$i]}" "${VERDICT[$i]}" "${LANDED_AT[$i]}"; done\n'
        scripts={}
        for k,s in variants.items():
            f=p/f'{k}.sh';f.write_text(setup+history(s)+receipt(s)+tail);scripts[k]=f
        rows=[]
        for i in range(5):
            out={};timings={}
            order=list(scripts);order=order[i%4:]+order[:i%4]
            for k in order:
                work=p/f'work-{k}';work.mkdir(exist_ok=True)
                t=time.perf_counter();v=run(['bash',str(scripts[k]),str(work),str(origin),str(approved)],p);timings[k]=time.perf_counter()-t
                out[k]=(v,hashlib.sha256((work/'landed-receipts').read_bytes()).hexdigest())
            if len(set(out.values()))!=1:raise RuntimeError('receipt rows or verdict mismatch')
            rows.append(timings)
        return dict(evidence='actual_extracted_code_fixture',baseline=PIN,commits=2500,receipts=52500,claims=200,raw=rows,comparisons=stats(rows),correctness='identical receipt file bytes and claim decisions across all four variants; claim/Git checks mocked')
def group():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);variants=[]
        for i in range(2):
            v=p/str(i);v.mkdir();run(['git','init','-q'],v)
            for path in ('tools/batch_lib.sh','tests/test_batch_group_rebase.sh'):download(v,path)
            if i:apply(v,401590)
            variants.append(v)
        original=(variants[0]/'tests/test_batch_group_rebase.sh').read_bytes()
        new=(variants[1]/'tests/test_batch_group_rebase.sh').read_bytes()
        (variants[1]/'tests/test_batch_group_rebase.sh').write_bytes(original)
        pairs=[]
        for i in range(3):
            ts={}
            for j in ([1,0] if i%2==0 else [0,1]):
                t=time.perf_counter();out=run(['bash','tests/test_batch_group_rebase.sh'],variants[j]);ts[j]=time.perf_counter()-t
                if b'all checks passed' not in out:raise RuntimeError('missing success marker')
            pairs.append([ts[0],ts[1]])
        (variants[1]/'tests/test_batch_group_rebase.sh').write_bytes(new)
        out=run(['bash','tests/test_batch_group_rebase.sh'],variants[1])
        if b'all checks passed' not in out:raise RuntimeError('new test failed')
        return dict(pr=401590,baseline=PIN,evidence='actual_upstream_integration_suite',correctness='original suite both variants; added mixed delta test patched variant',raw_pairs_seconds=pairs,**summarize(pairs),limitations='whole small correctness suite includes fixed sleep and setup; not isolated large group runtime')
if __name__=='__main__':
    mode=sys.argv[1];r=group() if mode=='group' else site()
    out=ROOT/'benchmarks'/f'next-{mode}.json';out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
