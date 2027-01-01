"""Phase 11 exact historical component tests; bounded fixtures, no upstream writes."""
import ast,functools,gzip,hashlib,json,os,pathlib,re,subprocess,sys,tempfile,time,unicodedata
from .merged_infra import ROWS,sources,run,git
from .actual_preflight import ROOT
from .benchmarks import summarize
def methods(src,cls,names,namespace):
    tree=ast.parse(src.decode());c=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls)
    nodes=[n for n in c.body if isinstance(n,ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned methods>','exec'),namespace)
    return type('Fixture',(),{n.name:namespace[n.name] for n in nodes})
def physics(p):
    src=sources(331051,'tools/physics_merge.py');head='a'*40;oids=[str(i)*40 for i in range(1,6)];parts=['evidence','physics','problem','attempt']
    trees={oids[i]:[{'path':part,'type':'tree','mode':'040000','sha':oids[i+1]}] for i,part in enumerate(parts)}
    trees[oids[-1]]=[{'path':'run.py','type':'blob','mode':'100644','sha':'b'*40,'size':42}]
    results={}
    for mode,b in src.items():
        C=methods(b,'GitHub',{'tree_at','folder_oid','tree_entries'},{'re':re,'SHA_RE':re.compile('[0-9a-f]{40}'),'subprocess':subprocess})
        obj=C();obj.repo='fixture/repo';obj.use_graphql_tree=True;calls=[]
        def read(path,data=None):
            calls.append(path)
            if path=='graphql':return {'data':{'repository':{'object':{'oid':head,'file':{'oid':oids[-1],'type':'tree','mode':0o40000}}}}}
            if '/git/commits/' in path:return {'tree':{'sha':oids[0]}}
            oid=path.rsplit('/',1)[1];return {'sha':oid,'truncated':False,'tree':trees[oid]}
        obj.read=read;result=obj.tree_at(head,'/'.join(parts));results[mode]={'calls':len(calls),'entries':result}
    if results['before']['entries']!=results['after']['entries'] or [results[m]['calls'] for m in ('before','after')]!=[6,2]:raise ValueError('folder contract mismatch')
    return {'metric':'mock API calls','counts':{'before':6,'after':2},'correctness':'Identical verified folder entries, modes, SHA and size','limitations':'Successful GraphQL path only; no network latency measured; fallback and throttling require additional coverage.'}
def catalogue(p):
    src=sources(336571,'tools/proposal_check.py');d=p/'data';d.mkdir()
    def write(name,obj):(d/name).write_text(json.dumps(obj))
    write('catalog.json',{'problems':[{'id':f'p{i}','title':f'Fixture problem number {i}'} for i in range(15000)]})
    write('extra.json',{'problems':[{'id':f'q{i}','title':f'Fixture extra number {i}'} for i in range(15000)]})
    write('extra2.json',{'rows':[[f'r{i}',f'Fixture third number {i}'] for i in range(15000)]})
    with gzip.open(d/'extra3.json.gz','wt') as f:json.dump({'rows':[[i,f'Fixture fourth number {i}'] for i in range(15000)]},f)
    folder=p/'content/proposals';folder.mkdir(parents=True)
    (folder/'fresh.json').write_text('{"id":"fresh","title":"Fresh proposal title"}')
    rows=[]
    for i in range(5):
        row={};results={}
        for mode in ('before','after') if i%2==0 else ('after','before'):
            tree=ast.parse(src[mode].decode());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('norm_title','_adder','_data_catalogue','known_catalogue')]
            ns={'ROOT':str(p),'os':os,'re':re,'json':json,'gzip':gzip,'unicodedata':unicodedata,'functools':functools}
            exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned catalogue>','exec'),ns)
            start=time.perf_counter();result=None
            for _ in range(4):result=ns['known_catalogue']()
            row[mode]={'seconds':time.perf_counter()-start};results[mode]=result
            if 'fresh' not in result[0] or 'fresh' in ns['known_catalogue']('fresh.json')[0]:raise ValueError('proposal skip mismatch')
        if results['before']!=results['after']:raise ValueError('catalogue mismatch')
        rows.append(row)
    return {'metric':'four catalogue builds (60,000 controlled records)','rows':rows,'timings':summarize([(r['before']['seconds'],r['after']['seconds']) for r in rows]),'correctness':'Identical ID/title sets and proposal exclusion','limitations':'One component of a broad bot PR; no vote throughput claim.'}
def telemetry(p):
    src=sources(299200,'tools/oma.sh');scripts={}
    for mode,b in src.items():
        s=b.decode();enc=re.search(r'^enc\(\) \{.*\}$',s,re.M).group();fn=re.search(r'^record_attempt_metrics\(\) \{.*?^\}',s,re.M|re.S).group()
        f=p/f'{mode}.sh';f.write_text(enc+'\n'+fn+'\nSITE=http://fixture.invalid\ncurl() { printf "%s\\0" "$@" >> "$OUT"; }\nfor i in $(seq 1 30); do record_attempt_metrics "fixture / + ü" 2 "category" true "done"; done\n');scripts[mode]=f
    rows=[]
    for i in range(5):
        row={};outputs={}
        for mode in ('before','after') if i%2==0 else ('after','before'):
            out=p/f'{i}-{mode}.out';start=time.perf_counter()
            run(['bash',str(scripts[mode])],p,{'OUT':str(out),'OMA_INPUT_TOKENS':'12','OMA_OUTPUT_TOKENS':'34','OMA_MODEL':'fixture'})
            row[mode]={'seconds':time.perf_counter()-start};outputs[mode]=out.read_bytes()
        if outputs['before']!=outputs['after']:raise ValueError('request bytes differ')
        rows.append(row)
    return {'metric':'30 local telemetry calls, curl mocked','rows':rows,'timings':summarize([(r['before']['seconds'],r['after']['seconds']) for r in rows]),'counts':{'before':60,'after':30},'correctness':'All emitted curl arguments byte identical','limitations':'Python launches counted from extracted function; telemetry only, not oma next or live network.'}
def refmap(p):
    src=sources(342327,'tools/batch_lib.sh');commands={}
    for mode,b in src.items():
        lines=[l for l in b.decode().splitlines() if 'timeout "$mt" git -C "$WS" fetch' in l]
        if len(lines)!=1:raise ValueError('fetch line not unique')
        commands[mode]=lines[0].split('&& timeout "$mt" ',1)[1].split(' && break',1)[0]
    origin=p/'origin';origin.mkdir();git(origin,'init','-qb','main');git(origin,'config','user.name','fixture');git(origin,'config','user.email','fixture@example.invalid');(origin/'x').write_text('old');git(origin,'add','.');git(origin,'commit','-qm','old')
    clients={}
    for mode in commands:
        dst=p/mode;git(p,'clone','-q',origin.as_uri(),str(dst));clients[mode]=dst
    (origin/'x').write_text('new');git(origin,'commit','-qam','new');tip=git(origin,'rev-parse','HEAD').strip()
    results={}
    for mode,dst in clients.items():
        lock=dst/'.git/refs/remotes/origin/main.lock';lock.parent.mkdir(parents=True,exist_ok=True);lock.touch()
        env={**os.environ,'WS':str(dst),'GIT_ALLOW_PROTOCOL':'file','GIT_CONFIG_GLOBAL':'/dev/null'}
        start=time.perf_counter();q=subprocess.run(['bash','-c','ntips=(); '+commands[mode]],cwd=dst,env=env,capture_output=True,timeout=30)
        results[mode]={'rc':q.returncode,'seconds':time.perf_counter()-start,'stderr':q.stderr.decode()[-1000:]}
        if mode=='after' and (q.returncode or git(dst,'rev-parse','refs/batch/main').strip()!=tip):raise ValueError('target ref not updated')
    if results['before']['rc']==0:raise ValueError('baseline did not reproduce lock failure')
    return {'metric':'fetch under unrelated tracking-ref lock','outcomes':results,'correctness':'After fetch succeeds and explicit destination equals origin tip; baseline fails under lock','limitations':'Actual extracted fetch command, one controlled lock scenario; not full startup or retry timing.'}
def main(pr):
    r={**ROWS[pr],'evidence':'exact_merged_revision_component','status':'blocked'}
    try:
        with tempfile.TemporaryDirectory() as d:r.update({331051:physics,336571:catalogue,299200:telemetry,342327:refmap}[pr](pathlib.Path(d)))
        r['status']='completed'
    except Exception as e:r['reason']=str(e)
    (ROOT/f'benchmarks/merged-{pr}.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2),flush=True)
    return int(r['status']!='completed')
if __name__=='__main__':sys.exit(main(int(sys.argv[1])))
