"""Diagnose shallow commit-graph restrictions on a local treeless Git transport."""
import json, os, pathlib, random, resource, subprocess, tempfile, time
from .benchmarks import summarize
from .actual_preflight import ROOT

def command(args,cwd,stdin=None,check=True):
    env={**os.environ,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'file','LC_ALL':'C'}
    t=time.perf_counter()
    r=subprocess.run(['git',*args],cwd=cwd,input=stdin,capture_output=True,env=env,timeout=180)
    elapsed=time.perf_counter()-t
    if check and r.returncode:raise RuntimeError(f'{args}: {r.stderr.decode(errors="replace")}')
    return r,elapsed

def fixture(p,commits):
    origin=p/'origin.git';command(['init','--bare','-q',str(origin)],p)
    stream=[];main=0
    for i in range(1,commits+1):
        side=i%10==9
        stream.extend([f'commit refs/heads/{"side" if side else "main"}',f'mark :{i}',f'committer Fixture <f@x> {1700000000+i} +0000','data 1','x'])
        if main:stream.append(f'from :{main}')
        if i%10==0:stream.append(f'merge :{i-1}')
        stream.append('')
        if not side:main=i
    stream.append('done')
    command(['-C',str(origin),'fast-import','--quiet'],p,('\n'.join(stream)+'\n').encode())
    for k in ('allowFilter','allowAnySHA1InWant'):command(['-C',str(origin),'config','uploadpack.'+k,'true'],p)
    head=command(['-C',str(origin),'rev-parse','main'],p)[0].stdout.decode().strip()
    return origin,head

def measure(p,origin,head,depth,targets,variant,trial):
    g=p/f'{variant}-{trial}.git'
    command(['init','--bare','-q',str(g)],p)
    command(['config','remote.origin.url',origin.as_uri()],g)
    command(['config','remote.origin.promisor','true'],g)
    command(['config','remote.origin.partialclonefilter','tree:0'],g)
    start=time.perf_counter()
    args=['fetch','-q','--no-tags','--filter=tree:0']
    if variant!='complete':args+=['--depth',str(depth)]
    _,fetch=command(args+['origin',head],g)
    packs=sum(f.stat().st_size for f in (g/'objects/pack').glob('*.pack'))
    shallow=command(['rev-parse','--is-shallow-repository'],g)[0].stdout.strip()==b'true'
    count=int(command(['rev-list','--count',head],g)[0].stdout)
    write=None;write_rc=None;write_stderr=''
    if variant!='shallow_baseline':
        r,write=command(['commit-graph','write','--stdin-commits'],g,(head+'\n').encode(),check=False)
        write_rc=r.returncode;write_stderr=r.stderr.decode(errors='replace')
    path=g/'objects/info/commit-graph';graph=path.exists()
    # Restrict decisions to known commits in both fetched histories; compare missing-object outcomes separately.
    listing,listing_s=command(['rev-list','--parents',head],g)
    verdicts=[];query_s=0
    for a,b in targets:
        r,t=command(['--no-lazy-fetch','merge-base','--is-ancestor',a,b],g,check=False);query_s+=t
        verdicts.append(r.returncode)
    total=time.perf_counter()-start
    return dict(variant=variant,trial=trial,fetch_s=fetch,pack_bytes=packs,shallow=shallow,commit_count=count,graph_write_s=write,graph_write_rc=write_rc,graph_write_stderr=write_stderr,graph_exists=graph,graph_bytes=path.stat().st_size if graph else 0,listing_s=listing_s,query_s=query_s,total_s=total,verdicts=verdicts)

def experiment(commits,depth,queries,pairs):
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);origin,head=fixture(p,commits)
        # Discover shallow-visible history separately: never assume depth equals count for a merge DAG.
        probe=p/'probe.git';command(['init','--bare','-q',str(probe)],p)
        command(['fetch','-q','--no-tags','--filter=tree:0','--depth',str(depth),origin.as_uri(),head],probe)
        visible=command(['rev-list',head],probe)[0].stdout.decode().splitlines()
        rng=random.Random(311061); common=[(rng.choice(visible),head) for _ in range(queries)]
        common[0]=(head,visible[-1])
        all_commits=command(['-C',str(origin),'rev-list',head],p)[0].stdout.decode().splitlines()
        visible_set=set(visible)
        old=next((x for x in reversed(all_commits) if x not in visible_set),None) if len(visible)<len(all_commits) else None
        targets=common+([(old,head)] if old else [])
        rows=[]
        for i in range(pairs):
            order=['shallow_baseline','shallow_patch','complete']
            order=order[i%3:]+order[:i%3]
            by={}
            for v in order:
                row=measure(p,origin,head,depth,targets,v,i);by[v]=row;rows.append(row)
            a,b,c=(by[x] for x in ('shallow_baseline','shallow_patch','complete'))
            if a['verdicts']!=b['verdicts']:raise RuntimeError('original patch changes decisions')
            if a['verdicts'][:queries]!=c['verdicts'][:queries]:raise RuntimeError('complete history changes common decisions')
            if not c['graph_exists']:raise RuntimeError('complete history graph not created')
            if old and c['verdicts'][-1]!=0:raise RuntimeError('complete history missing old ancestor')
        comparisons={}
        for v in ('shallow_patch','complete'):
            a=[r for r in rows if r['variant']=='shallow_baseline'];b=[r for r in rows if r['variant']==v]
            comparisons[v]=summarize([(x['total_s'],y['total_s']) for x,y in zip(a,b)])
        return dict(commits=commits,depth=depth,queries=queries,pairs=pairs,old_ancestor_probe=bool(old),common_decisions_equal=True,rows=rows,comparisons=comparisons,process_children_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,limitations='Local synthetic origin; pack bytes on disk proxy transfer; RSS is aggregate child high-water mark, not per variant. Complete history changes visibility of older commits. No production networking.')

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--commits',type=int,choices=[20000,50000],required=True);args=a.parse_args()
    r=experiment(args.commits,20000,200,3)
    out=ROOT/'benchmarks'/f'graph-diagnostic-{args.commits}.json';out.write_text(json.dumps(r,indent=2)+'\n')
    # Print concise results; retain full decisions in artifact.
    print(json.dumps({**r,'rows':[{k:v for k,v in x.items() if k!='verdicts'}|{'old_ancestor_rc':x['verdicts'][-1] if r['old_ancestor_probe'] else None} for x in r['rows']]},indent=2))
