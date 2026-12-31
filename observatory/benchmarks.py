"""Read-only PR inventory and trusted paired benchmark utilities."""
import argparse, hashlib, json, math, random, re, statistics, subprocess, tempfile, time
from pathlib import Path
from .collector import Client, BASE, REPO, Budget

KEYWORDS=re.compile(r'performance|speed|faster|slow|cache|latency|throughput|optim|batch|checkout|fetch|reuse|overhead|timeout|parallel|memory|reduce|avoid|skip|index|negotiat',re.I)
def candidate(p):
    return bool(KEYWORDS.search(p.get('title','')) and ('infra' in p.get('title','').lower() or any(KEYWORDS.search(x.get('name','')) for x in p.get('labels',[]))))
def discover(c, max_pages=5):
    rows=[]; complete=False
    for page in range(1,max_pages+1):
        ps=c.get(BASE+'/pulls',{'state':'open','sort':'updated','direction':'desc','per_page':100,'page':page})
        rows.extend(p for p in ps if candidate(p))
        if len(ps)<100: complete=True;break
    return rows,complete
def overlap(a,b):
    if a.get('files') is None or b.get('files') is None: return None
    return sorted(set(a['files']) & set(b['files']))
def inventory(c, numbers, merged, max_pages=0):
    base=c.get(BASE+'/branches/main')['commit']['sha']
    selected=set(numbers); complete=False
    if max_pages:
        ps,complete=discover(c,max_pages);selected.update(p['number'] for p in ps)
    rows=[]
    for n in sorted(selected|set(merged)):
        p=c.get(BASE+f'/pulls/{n}')
        files=None
        if p.get('changed_files',3001)<=3000:
            try:
                f=list(c.pages(BASE+f'/pulls/{n}/files',{},max_pages=31))
                if len(f)==p.get('changed_files'):files=[x['filename'] for x in f]
            except Budget:raise
        rows.append(dict(pr=n,title=p['title'],state='merged' if p.get('merged') else p['state'],head=p['head']['sha'],base=p['base']['sha'],mergeable=p.get('mergeable'),files=files,url=p['html_url'],evidence='author_report_only'))
    return {'baseline':base,'discovery_complete':complete,'rows':rows,'overlaps':[{'a':a['pr'],'b':b['pr'],'files':f} for i,a in enumerate(rows) for b in rows[i+1:] if (f:=overlap(a,b))]}
def quantile(xs,p):
    x=sorted(xs);i=(len(x)-1)*p;lo=int(i);hi=min(lo+1,len(x)-1);return x[lo]+(x[hi]-x[lo])*(i-lo)
def summarize(pairs):
    if not pairs or any(not math.isfinite(v) or v<=0 for pair in pairs for v in pair):raise ValueError('positive finite paired timings required')
    a,b=zip(*pairs); ratios=[y/x for x,y in pairs]; rng=random.Random(2026)
    boot=[statistics.median(rng.choices(ratios,k=len(ratios))) for _ in range(2000)]
    return {'pairs':len(pairs),'baseline_median_s':statistics.median(a),'treatment_median_s':statistics.median(b),'baseline_p95_s':quantile(a,.95),'treatment_p95_s':quantile(b,.95),'median_paired_reduction_pct':100*(1-statistics.median(ratios)),'bootstrap_95_pct':[100*(1-quantile(boot,.975)),100*(1-quantile(boot,.025))]}
def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.PIPE,timeout=60)
def git_index_trial(files=200,existing=2000,repetitions=10):
    """Mechanism-only reproduction: sequential versus batched index writes.
    No upstream code, no network and no credentials. Identical tree gate."""
    if not 1<=files<=1000 or not 1<=existing<=200000 or not 3<=repetitions<=30:raise ValueError('workload outside bounds')
    pairs=[]
    with tempfile.TemporaryDirectory() as d:
        git(d,'init','-q'); blob=subprocess.run(['git','-C',d,'hash-object','-w','--stdin'],input=b'fixture',stdout=subprocess.PIPE,check=True).stdout.decode().strip()
        def update(records):
            subprocess.run(['git','-C',d,'update-index','-z','--index-info'],input=records,check=True,timeout=60,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        old=[f'100644 {blob}\tbase/{i}.lean\0'.encode() for i in range(existing)]
        new=[f'100644 {blob}\tnew/{i}.lean\0'.encode() for i in range(files)]
        update(b''.join(old)); base=git(d,'write-tree').strip().decode()
        def trial(batch):
            git(d,'read-tree',base);start=time.perf_counter()
            if batch:update(b''.join(new))
            else:
                for r in new:update(r)
            tree=git(d,'write-tree').strip();return time.perf_counter()-start,tree
        for i in range(repetitions):
            if i%2:a,ta=trial(False);b,tb=trial(True)
            else:b,tb=trial(True);a,ta=trial(False)
            if ta!=tb:raise RuntimeError('tree mismatch')
            pairs.append((a,b))
    return {'pr':188728,'related_pr':401590,'evidence':'mechanism_only','correctness':'identical synthetic Git tree IDs','workload':{'files':files,'existing':existing},'git_version':subprocess.check_output(['git','--version'],text=True).strip(),'raw_pairs_seconds':pairs,**summarize(pairs)}
def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='command',required=True)
    q=s.add_parser('discover');q.add_argument('--prs',nargs='*',type=int,default=[162891,164271,188728,401590,161905,311061,329372,407911,407913,385014,411973,379917,330793,209732]);q.add_argument('--merged',nargs='*',type=int,default=[344302,338047,334482,336571,411750,342327]);q.add_argument('--pages',type=int,default=0);q.add_argument('--budget',type=int,default=80);q.add_argument('--output',default='benchmarks/inventory.json')
    q=s.add_parser('git-index');q.add_argument('--files',type=int,default=200);q.add_argument('--existing',type=int,default=2000);q.add_argument('--pairs',type=int,default=10);q.add_argument('--output',default='benchmarks/git-index.json')
    a=p.parse_args()
    if a.command=='discover':
        if not 0<=a.pages<=10 or not 1<=a.budget<=200:raise ValueError('invalid budget')
        r=inventory(Client(a.budget),a.prs,a.merged,a.pages)
    else:r=git_index_trial(a.files,a.existing,a.pairs)
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
