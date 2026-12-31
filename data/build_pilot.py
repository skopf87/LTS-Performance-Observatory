"""Rebuild the reviewed pilot snapshot from exact retrieved source excerpts."""
from observatory.core import parse_check_log, epoch
from pathlib import Path
import json
samples=[
(417713,'19536cc4b50fe5a7cd6cdf2200743e6bcf15d100',52864336171,163653575529,'2026-12-30T23:41:56Z','2026-12-30T23:49:09Z','a9a96022f4f6fe6fd5a76342aa67c58c8ad56b82','A','proofs/mo-514660.R1.H3.lean','2026-12-30T23:43:45.8887775Z','2026-12-30T23:43:47.4665447Z','2026-12-30T23:45:29.7538768Z','lint=1.10 prepare=0.13 stage=0.42 build=10.34 lean=4.59 audit=0.05 total=16.63','2026-12-30T23:45:29.7830246Z','2026-12-30T23:45:30.9842741Z'),
(417712,'2407f17139449504f00858a580932af88a36a3d6',52864280562,163653390635,'2026-12-30T23:41:43Z','2026-12-30T23:49:09Z','593bd3996e6329f34c4c1383e767ad7c76747b6e','M','proofs/mo-362200-c2.lean','2026-12-30T23:43:27.6743035Z','2026-12-30T23:43:29.2417089Z','2026-12-30T23:45:12.8684782Z','lint=1.23 prepare=0.10 stage=0.38 build=6.37 lean=5.70 audit=0.05 total=13.84','2026-12-30T23:45:12.8957364Z','2026-12-30T23:45:14.0130810Z'),
(417696,'bf11585992f21846c9febd7e73ef61726138aa65',52863909640,163652124638,'2026-12-30T23:40:30Z','2026-12-30T23:46:04Z','ce55c40269849e27bdfeca1fb21e3a332526afcc','A','proofs/e-det-exact-matching.R1.H1.lean','2026-12-30T23:40:47.8876457Z','2026-12-30T23:40:49.6613712Z','2026-12-30T23:42:28.5053345Z','lint=0.33 prepare=0.15 stage=0.58 build=14.29 lean=5.10 audit=0.07 total=20.52','2026-12-30T23:42:28.5991509Z','2026-12-30T23:42:31.0106257Z')]
root=Path(__file__).parent; (root/'excerpts').mkdir(exist_ok=True)
events=[]
for pr,head,run,job,created,merged,commit,change,path,start,diff,timing,phases,accepted,end in samples:
    # Selected original lines, including first/last timestamp. Not complete logs.
    raw=f"{start} Current runner version: '2.338.2'\n{diff} {change}\t{path}\n{timing} check times: {phases}\n{accepted} accepted - kernel accepted; axioms within propext, Classical.choice, Quot.sound\n{end} ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/upload-artifact@v4. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/\n"
    (root/'excerpts'/f'{job}.log').write_text(raw)
    events.append(parse_check_log(raw,pr,head,job,run,1,created))
    events.append({'category':'publication','ts':merged,'payload':{'pr':pr,'head':head,'commit':commit,'path':path,'change':change,'created_at':created,'timestamp_basis':'github_pr_merge'},'source':f'https://github.com/lefttosolve2/open-math-agents/pull/{pr}','key':[commit,path]})
seed={'scope':{'selection':'Three accepted and merged proof PRs selected from ten recent merged PRs on December 30, 2026; not a random sample. One is a proof replacement.','window_utc':'2026-12-30 23:00–24:00 UTC','full_population':False,'retrieval_date':'2026-12-31','sources':'GitHub PR metadata, changed-file names, matching workflow run/job metadata, and exact emitted job log lines.'},'events':events}
ci=json.loads((root/'ci_jobs.json').read_text())
for job,name,start,end in ci['jobs']:
    seed['events'].append({'category':'ci_job','ts':end,'payload':{'run':ci['run'],'job':job,'name':name,'conclusion':'success','started_at':start,'completed_at':end,'duration_s':round(epoch(end)-epoch(start),6),'duration_basis':'log_span'},'source':f"https://github.com/lefttosolve2/open-math-agents/actions/runs/{ci['run']}/job/{job}",'key':[job,1]})
seed['scope']['ci_selection']=ci['selection']
(root/'pilot.json').write_text(json.dumps(seed,indent=2)+'\n')
