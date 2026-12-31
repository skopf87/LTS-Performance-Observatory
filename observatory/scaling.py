"""Bounded scaling grid, raw pairs and setup-adjusted graph results."""
import argparse,json,statistics
from pathlib import Path
from .benchmarks import git_index_trial,summarize
from .experiments import graph_trial,receipt_trial
GRID={
 'index':[(10000,1),(50000,20),(50000,200),(100000,200),(200000,200)],
 'graph':[(5000,10),(20000,1),(20000,10),(20000,200),(50000,200),(50000,1000)],
 'receipts':[(50000,1),(150000,1),(150000,2),(150000,20),(150000,200),(500000,200),(500000,500)]
}
def run(kind,cell):
    n,k=GRID[kind][cell]
    if kind=='index':r=git_index_trial(k,n,5)
    elif kind=='graph':
        r=graph_trial(n,k,5)
        r['setup_adjusted']=summarize([(a,b+r['graph_build_s']) for a,b in r['raw_pairs_seconds']])
        r['setup_note']='One measured graph write cost applied to each paired query workload; not separately replicated.'
    else:r=receipt_trial(n,k,5)
    r.update(experiment=kind,cell=cell,scale_parameters=[n,k])
    return r
def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=GRID);p.add_argument('cell',type=int);a=p.parse_args()
    if not 0<=a.cell<len(GRID[a.kind]):p.error('invalid cell')
    r=run(a.kind,a.cell);out=Path('benchmarks/scaling')/f'{a.kind}-{a.cell}.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
