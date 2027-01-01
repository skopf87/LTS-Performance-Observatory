import json,sys
from .actual_preflight import ROOT
from .worker_lean import main
if __name__=='__main__':
    p=json.loads((ROOT/'benchmarks/replay-plan.json').read_text());name=sys.argv[1]
    if p['status']!='completed':raise ValueError('blocked replay plan')
    r={**p['plans'][name],'snapshot_sha256':p['snapshot_sha256'],'snapshot_generated_at':p['snapshot_generated_at'],'eligible_revisions':p['eligible_revisions'],'candidate_blocks':p['candidate_blocks']}
    sys.exit(main(name,True,replay=r))
