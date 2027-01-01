"""Exact merged revision component fixtures. No production network calls during measurements."""
import hashlib,json,os,pathlib,re,subprocess,sys,tempfile,time,urllib.request
from .actual_preflight import ROOT
from .benchmarks import summarize
ROWS={r['pr']:r for r in json.loads((ROOT/'benchmarks/merged-infra.json').read_text())}
def fetch(ref,path):
    with urllib.request.urlopen(f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{ref}/{path}',timeout=30) as r:b=r.read(2000001)
    if len(b)>2000000:raise ValueError('source cap')
    return b
def run(args,cwd,env=None):
    e={**os.environ,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_ALLOW_PROTOCOL':'file','GIT_TERMINAL_PROMPT':'0',**(env or {})}
    p=subprocess.run(args,cwd=cwd,env=e,capture_output=True,timeout=180)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-2000:])
    return p.stdout
def git(p,*args,**kw):return run(['git',*args],p,**kw)
def sources(pr,path):
    row=ROWS[pr];return {k:fetch(row[k],path) for k in ('before','after')}
def grouped(p):
    src=sources(334482,'tools/proof_checkout.py')
    origin=p/'origin';origin.mkdir();git(origin,'init','-qb','main');git(origin,'config','user.name','Fixture');git(origin,'config','user.email','fixture@example.invalid');git(origin,'config','uploadpack.allowFilter','true')
    paths=['statements/p.lean','reductions/p.R1.lean','statements/p.R1.H1.lean','reductions/p.R1.H1.R2.lean']
    proof='proofs/p.R1.H1.R2.H1.lean'
    for i,f in enumerate(paths+['tools/placeholder']):
        q=origin/f;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(f'fixture {i}\n')
    git(origin,'add','.');git(origin,'commit','-qm','base');git(origin,'switch','-qc','submission')
    q=origin/proof;q.parent.mkdir();q.write_text('fixture proof\n');git(origin,'add','.');git(origin,'commit','-qm','proof');git(origin,'switch','main');git(origin,'merge','--no-ff','-qm','merge','submission')
    rows=[]
    for i in range(5):
        row={}
        for mode in (('before','after') if i%2==0 else ('after','before')):
            dst=p/f'{i}-{mode}';git(p,'clone','-q','--depth=2','--filter=blob:none','--no-checkout',origin.as_uri(),str(dst));git(dst,'sparse-checkout','set','tools');git(dst,'checkout','-q')
            helper=dst/'tools/helper.py';helper.write_bytes(src[mode]);trace=p/f'{i}-{mode}.trace';trace.touch()
            env={'GIT_TRACE':str(trace)};start=time.perf_counter()
            if mode=='after':run([sys.executable,'-I',str(helper),'--prefetch',proof],dst,env)
            blob=git(dst,'show',f'HEAD:{proof}',env=env);q=dst/proof;q.parent.mkdir(exist_ok=True);q.write_bytes(blob)
            run([sys.executable,'-I',str(helper),proof],dst,env)
            elapsed=time.perf_counter()-start
            expected=paths+[proof]
            if any((dst/f).read_bytes()!=(origin/f).read_bytes() for f in expected):raise RuntimeError('restored bytes differ')
            row[mode]={'seconds':elapsed,'fetches':trace.read_text().count('built-in: git fetch ')}
        rows.append(row)
    return {'rows':rows,'timings':summarize([(r['before']['seconds'],r['after']['seconds']) for r in rows]),'metric':'local lazy Git fetch invocations and elapsed seconds','correctness':'all five restored files byte-identical in both arms','limitations':'Actual helper at exact merge parent and merge; local file protocol, five pairs, no remote network latency or full Lean check.'}
def catalogue(p):
    src=sources(404741,'lib/catalog.ts')
    # Extract the identical loop region from each version; only TS annotation
    # outside the loop is omitted. Execute actual loop in Node with mocked data.
    scripts={}
    for mode,b in src.items():
        s=b.decode();start=s.index('    for (const p of order) {',s.index('export async function search('));end=s.index('\n  }\n  const erdos',start)
        loop=s[start:end]
        f=p/f'{mode}.mjs'
        f.write_text('''import {performance} from "node:perf_hooks";
function search(order,start,end,count,query) {
 let total=0, items=[], calls=0;
 const offeredHere=p=>{calls++;return p.eligible;};
 const isSolvedHere=(s,p)=>s.has(p.id);
 const result=(()=>{\n'''+loop+'''\n})();
 return {items:result.items.map(p=>p.id),hasMore:result.hasMore??(result.total>end),calls};
}
const order=Array.from({length:4000},(_,id)=>({id,eligible:id%5!==0}));
const cases=[[0,50],[100,150],[3150,3200],[3200,3250]];
const outputs=cases.map(([a,b])=>search(order,a,b,"hasMore",{offered:true}));
let t=performance.now();for(let i=0;i<1000;i++)search(order,0,50,"hasMore",{offered:true});
console.log(JSON.stringify({seconds:(performance.now()-t)/1000,outputs}));
''')
        scripts[mode]=f
    rows=[]
    for i in range(5):
        row={}
        for mode in (('before','after') if i%2==0 else ('after','before')):
            row[mode]=json.loads(run(['node',str(scripts[mode])],p))
        for x,y in zip(row['before']['outputs'],row['after']['outputs']):
            if (x['items'],x['hasMore'])!=(y['items'],y['hasMore']):raise RuntimeError('page mismatch')
        rows.append(row)
    return {'rows':rows,'timings':summarize([(r['before']['seconds'],r['after']['seconds']) for r in rows]),'metric':'eligibility calls and local loop elapsed seconds','correctness':'same page IDs and hasMore at beginning, middle, last and empty page; baseline total converted to hasMore','limitations':'Actual extracted loop, synthetic 4,000 cards and mocked eligibility; not full catalogue or MCP request latency.'}
def metadata(p):
    src=sources(328742,'tools/close_rejected.py')
    dep=sources(328742,'tools/sweep_dead.py')
    import ast
    def expression(b,name):
        tree=ast.parse(b.decode());matches=[n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
        if len(matches)!=1:raise ValueError('assignment missing')
        return matches[0]
    # Restrict evaluation to the exact string expression and its single
    # replace operation, not the module's top-level code or API client.
    def val(n,base=None):
        if isinstance(n,ast.Constant) and isinstance(n.value,str):return n.value
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Add):return val(n.left,base)+val(n.right,base)
        if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name) and n.value.id=='sd' and n.attr=='META_FIELDS':return base
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='replace' and len(n.args)==2 and not n.keywords:return val(n.func.value,base).replace(*[val(x,base) for x in n.args])
        raise ValueError('unsupported expression')
    fields={k:val(expression(src[k],'META_FIELDS'),val(expression(dep[k],'META_FIELDS'))) for k in src}
    if 'changedFiles' not in fields['before'] or 'changedFiles' in fields['after'] or fields['before'].replace(' changedFiles ',' ')!=fields['after']:raise RuntimeError('unexpected query difference')
    return {'metric':'GraphQL field selection','before_changedFiles':1,'after_changedFiles':0,'correctness':'only changedFiles removed, other fields identical','limitations':'Static actual query contract; no GraphQL latency measurement or remote API calls.'}
def main(pr):
    r={**ROWS[pr],'evidence':'exact_merged_revision_component','status':'blocked'}
    try:
        with tempfile.TemporaryDirectory() as d:r.update({334482:grouped,404741:catalogue,328742:metadata}[pr](pathlib.Path(d)))
        r['status']='completed'
    except Exception as e:r['reason']=str(e)
    (ROOT/f'benchmarks/merged-{pr}.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
    return int(r['status']!='completed')
if __name__=='__main__':sys.exit(main(int(sys.argv[1])))
