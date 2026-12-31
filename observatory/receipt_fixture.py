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
class ReceiptFixture:
    """Actual receipt fragments, identical synthetic history, no external writes."""
    def __init__(self,p):
        p.mkdir(parents=True,exist_ok=True)
        variants={}
        for name,patches in [('base',[]),('combined',[407913,407911])]:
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
        self.p=p;self.scripts=scripts;self.origin=origin;self.approved=approved;self.commits=commits
        self.expected=None
    def measure(self,optimized):
        k='combined' if optimized else 'base'
        work=self.p/('measure-'+k);work.mkdir(exist_ok=True)
        started=time.perf_counter()
        v=run(['bash',str(self.scripts[k]),str(work),str(self.origin),str(self.approved)],self.p)
        digest=hashlib.sha256((work/'landed-receipts').read_bytes()).hexdigest()
        for oid in self.commits[:200]:
            run(['git','cat-file','-e',oid+'^{commit}'],self.origin)
        tree=run(['git','rev-parse','main^{tree}'],self.origin)
        elapsed=time.perf_counter()-started
        fingerprint=(hashlib.sha256(v).hexdigest(),digest,tree.decode().strip())
        if self.expected is None:self.expected=fingerprint
        if fingerprint!=self.expected:raise RuntimeError('receipt decisions or Git tree mismatch')
        return {'seconds':elapsed,'decisions_sha256':fingerprint[0],'receipts_sha256':fingerprint[1],'tree':fingerprint[2]}
