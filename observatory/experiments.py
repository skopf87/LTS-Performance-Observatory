"""Independent mechanism experiments; synthetic inputs, no upstream code."""
import argparse, json, os, random, subprocess, tempfile, time
from pathlib import Path
from .benchmarks import summarize, git

def graph_trial(commits=20000, queries=200, pairs=5):
    if not 100<=commits<=50000 or not 1<=queries<=1000 or not 3<=pairs<=10: raise ValueError('bounds')
    rng=random.Random(311061)
    with tempfile.TemporaryDirectory() as d:
        git(d,'init','--bare','-q')
        # Fast-import constructs a deterministic DAG with a side branch merged every tenth commit.
        stream=[]; main=0
        for i in range(1,commits+1):
            side=i%10==9
            ref='refs/heads/side' if side else 'refs/heads/main'
            stream.extend([f'commit {ref}',f'mark :{i}',f'committer Fixture <fixture@example.invalid> {1700000000+i} +0000','data 1','x'])
            if main: stream.append(f'from :{main}')
            if i%10==0: stream.append(f'merge :{i-1}')
            stream.append('')
            if not side:main=i
        stream.append('done')
        subprocess.run(['git','-C',d,'fast-import','--quiet'],input=('\n'.join(stream)+'\n').encode(),check=True,timeout=120,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        heads=git(d,'rev-list','--all').decode().splitlines()
        assert len(heads)==commits
        targets=[(heads[rng.randrange(len(heads))],'refs/heads/main') for _ in range(queries)]
        targets[0]=(heads[-1],heads[0])
        if queries>1:targets[1]=(heads[0],heads[-1])
        start=time.perf_counter();git(d,'commit-graph','write','--reachable');build=time.perf_counter()-start
        size=(Path(d)/'objects/info/commit-graph').stat().st_size
        def trial(enabled):
            prefix=['-c','core.commitGraph='+('true' if enabled else 'false')]
            start=time.perf_counter()
            listing=git(d,*prefix,'rev-list','main')
            parents=git(d,*prefix,'rev-list','--parents','main')
            verdicts=[]
            for a,b in targets:
                r=subprocess.run(['git','-C',d,*prefix,'merge-base','--is-ancestor',a,b],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
                if r.returncode not in (0,1):raise RuntimeError('ancestry error')
                verdicts.append(r.returncode)
            return time.perf_counter()-start,(listing,parents,verdicts)
        timings=[]
        for i in range(pairs):
            if i%2:a,x=trial(False);b,y=trial(True)
            else:b,y=trial(True);a,x=trial(False)
            if x!=y:raise RuntimeError('graph results differ')
            timings.append((a,b))
        return dict(pr=311061,evidence='mechanism_only',workload=dict(commits=commits,ancestry_queries=queries,merge_every=10),correctness='identical rev-list, parent lists and ancestry decisions',graph_build_s=build,graph_bytes=size,git_version=git(d,'--version').decode().strip(),raw_pairs_seconds=timings,**summarize(timings))

def receipt_trial(history=150000,files=200,pairs=10):
    if not 100<=history<=500000 or not 1<=files<=500 or not 3<=pairs<=30:raise ValueError('bounds')
    rng=random.Random(407911)
    paths=[f'proofs/p{i}.lean' for i in range(files)]
    # Include duplicate receipt numbers, conflicting outcomes, and unrelated prerequisite rows.
    records=[(rng.randrange(max(1,history//2)),f'proofs/p{rng.randrange(files*20)}.lean',rng.choice(('accepted','rejected','fault')),i) for i in range(history)]
    records.extend([(1,paths[0],'rejected',history),(1,paths[0],'accepted',history+1)])
    def baseline():
        return [(tuple(r for r in records if r[1]==p),tuple(r for r in records if r[1]==p and r[2]=='rejected')) for p in paths]
    def treatment():
        index={p:[] for p in paths}
        for r in records:
            if r[1] in index:index[r[1]].append(r)
        return [(tuple(index[p]),tuple(r for r in index[p] if r[2]=='rejected')) for p in paths]
    timings=[]
    def trial(fn):
        t=time.perf_counter();result=fn();return time.perf_counter()-t,result
    for i in range(pairs):
        if i%2:a,x=trial(baseline);b,y=trial(treatment)
        else:b,y=trial(treatment);a,x=trial(baseline)
        if x!=y:raise RuntimeError('receipt mismatch')
        timings.append((a,b))
    return dict(pr=407911,evidence='mechanism_only',workload=dict(history=len(records),files=files),correctness='identical ordered matching rows and conflicts, including duplicate numbers',raw_pairs_seconds=timings,**summarize(timings))

def main():
    p=argparse.ArgumentParser();p.add_argument('experiment',choices=['graph','receipts']);p.add_argument('--small',action='store_true');p.add_argument('--output',required=True);a=p.parse_args()
    if a.experiment=='graph':r=graph_trial(100,5,3) if a.small else graph_trial()
    else:r=receipt_trial(100,3,3) if a.small else receipt_trial()
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
