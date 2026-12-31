"""Actual pinned upstream snippets, local fixtures, paired timings. No live writes."""
import hashlib,json,os,pathlib,re,subprocess,tempfile,time,urllib.request
from .benchmarks import summarize
from .actual_preflight import PIN,ALLOW,ROOT

def run(args, cwd, **kw):
    return subprocess.run(args,cwd=cwd,check=True,capture_output=True,timeout=180,**kw).stdout
def prepare(d,pr):
    p=pathlib.Path(d)
    for path in ALLOW[pr]:
        dest=p/path;dest.parent.mkdir(parents=True,exist_ok=True)
        with urllib.request.urlopen(f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{PIN}/{path}',timeout=30) as r:
            raw=r.read(8_000_001)
        if len(raw)>8_000_000:raise ValueError('file cap')
        dest.write_bytes(raw)
        if path.startswith('tools/'):dest.chmod(0o755)
    run(['git','init','-q'],p)
def function(s,name):
    m=re.search(r'^'+re.escape(name)+r'\(\) \{(?:[^\n]*\}[^\n]*$|[^\n]*\n.*?^\})',s,re.M|re.S)
    if not m:raise ValueError('missing function '+name)
    return m.group(0)
def receipt(s):
    start=s.index('reused=""',s.index('same_receipt() {'))
    marker='printf \'%s\\n\' "${SEQ[@]}" | awk'
    pos=s.find(marker,s.index('same_receipt() {'),start)
    pre=pos if pos>=0 else start
    end=s.index('SPLIT_SCANNED=1',start)
    return s[pre:end]
def pair(fn, variants, n=5):
    timings=[]
    for i in range(n):
        order=[1,0] if i%2==0 else [0,1];res={}
        for j in order:
            t=time.perf_counter();v=fn(variants[j]);res[j]=(time.perf_counter()-t,v)
        if res[0][1]!=res[1][1]:raise ValueError('output mismatch')
        timings.append([res[0][0],res[1][0]])
    return dict(raw_pairs_seconds=timings,**summarize(timings))
def receipts(d,variants):
    # Execute exact upstream loops; external receipt verification, claims and Git lookups mocked.
    p=pathlib.Path(d);h=p/'landed-receipts'
    h.write_text(''.join(f'{i} proofs/p{i}.lean alice - {"a"*40} claim\n' for i in range(1,150001)))
    setup=r'''
set -eo pipefail
BC=$1; N=200; SPLIT=none
declare -a SEQ PATHS HANDLE VERDICT LANDED_AT REASON KIND STATUS
for ((i=0;i<N;i++)); do SEQ[i]=$((i+1)); PATHS[i]="proofs/p$((i+1)).lean"; HANDLE[i]=alice; VERDICT[i]=""; done
same_receipt(){ [[ $2 == "${PATHS[$1]}" && $3 == "${HANDLE[$1]}" ]]; }
claim_held(){ return 0; }; changed_in(){ return 0; }; on_tree(){ return 0; }
die(){ printf '%s\n' "$1"; exit 5; }; log(){ :; }
'''
    tail='\nfor ((i=0;i<N;i++)); do printf "%s %s %s\\n" "${SEQ[$i]}" "${VERDICT[$i]}" "${LANDED_AT[$i]}"; done\n'
    scripts=[p/f'receipt-{i}.sh' for i in range(2)]
    for f,s in zip(scripts,variants):f.write_text(setup+receipt(s)+tail)
    def trial(f):return run(['bash',str(f),str(p)],p)
    r=pair(trial,scripts)
    # Both versions must refuse old conflicting receipt even if newer record matches.
    with h.open('a') as f:f.write('1 proofs/conflict.lean bob - '+ 'b'*40+' claim\n1 proofs/p1.lean alice - '+'a'*40+' claim\n')
    results=[subprocess.run(['bash',str(f),str(p)],capture_output=True,timeout=180) for f in scripts]
    if any(x.returncode!=5 for x in results) or results[0].stdout!=results[1].stdout:raise ValueError('conflict gate')
    return dict(r,correctness='identical 200 verdicts, duplicate conflict refusal',fixture='150000 synthetic receipts; external checks mocked')
def graph(d,variants):
    p=pathlib.Path(d);origin=p/'origin.git';run(['git','init','--bare','-q',str(origin)],p)
    stream=[]
    for i in range(1,20001):
        stream.extend(['commit refs/heads/main',f'mark :{i}',f'committer Fixture <f@x> {1700000000+i} +0000','data 1','x'])
        if i>1:stream.append(f'from :{i-1}')
        stream.append('')
    stream.append('done')
    run(['git','-C',str(origin),'fast-import','--quiet'],p,input=('\n'.join(stream)+'\n').encode())
    run(['git','-C',str(origin),'config','uploadpack.allowFilter','true'],p)
    run(['git','-C',str(origin),'config','uploadpack.allowAnySHA1InWant','true'],p)
    ws=p/'ws';run(['git','init','-q',str(ws)],p);run(['git','-C',str(ws),'remote','add','origin',origin.as_uri()],p)
    head=run(['git','-C',str(origin),'rev-parse','main'],p).decode().strip()
    ancestors=run(['git','-C',str(origin),'rev-list','main'],p).decode().splitlines()[::100]
    scripts=[]
    for i,s in enumerate(variants):
        script=p/f'graph-{i}.sh'
        script.write_text('set -eo pipefail\nWS=$1; BC=$2; mkdir -p "$BC"\n'+ '\n'.join(function(s,n) for n in ('head_graph','time_left','cut_secs','fetch_deadline'))+'\nhead_graph "$3"\n')
        scripts.append(script)
    def trial(script):
        import shutil
        bc=p/'bc';shutil.rmtree(bc,ignore_errors=True)
        run(['bash',str(script),str(ws),str(bc),head],p)
        g=bc/'graph.git'
        result=run(['git','-C',str(g),'rev-list','--parents',head],p)
        for a in ancestors:run(['git','-C',str(g),'merge-base','--is-ancestor',a,head],p)
        # A shallow fetch may not support graph construction: detect rather than hide this.
        graph_exists=(g/'objects/info/commit-graph').is_file()
        if script==scripts[1] and not graph_exists:raise ValueError('patched actual fetch produced no commit graph')
        return hashlib.sha256(result).hexdigest()
    return dict(pair(trial,scripts,3),correctness='identical parent lists; all sampled ancestors verified',fixture='local 20000-commit fetch plus 200 ancestry checks')
def main():
    import argparse
    a=argparse.ArgumentParser();a.add_argument('pr',type=int,choices=[311061,407911]);pr=a.parse_args().pr
    with tempfile.TemporaryDirectory() as d:
        prepare(d,pr);p=pathlib.Path(d);path=p/ALLOW[pr][0];before=path.read_text()
        run(['git','apply',str(ROOT/'benchmarks/patches'/f'{pr}.diff')],p);after=path.read_text()
        r=(graph if pr==311061 else receipts)(d,[before,after])
    r.update(pr=pr,baseline=PIN,evidence='actual_extracted_code_fixture')
    out=ROOT/'benchmarks'/f'actual-{pr}.json';out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
