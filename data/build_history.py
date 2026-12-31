"""Rebuild reviewed 24-hour snapshot. Use actual downloaded archives on first run;
thereafter replay the included exact verdict lines and matched done.tsv excerpts.
The original compressed archives are not redistributed. Their SHA256 values and
run identities are retained in the evidence manifest.
"""
import argparse,hashlib,io,json,zipfile
from pathlib import Path
from observatory.core import *
from observatory.collector import REPO,import_batch_zip
ROOT=Path(__file__).parent
H=ROOT/'history'; START='2026-12-30T00:00:00Z'; END='2026-12-31T00:00:00Z'

def event(category,ts,payload,source,key):return dict(category=category,ts=ts,payload=payload,source=source,key=key)
def publication(pr,head,commit,created,merged,path,change):return event('publication',merged,{'pr':pr,'head':head,'commit':commit,'path':path,'change':change,'created_at':created,'timestamp_basis':'github_pr_merge'},f'https://github.com/{REPO}/pull/{pr}',[commit,path])
def extract(archive_dir):
    inventory=json.loads((H/'run_inventory.json').read_text()); manifest=[]; staged=[]; relevant=set()
    for aid,rid,trigger,created in inventory:
        f=archive_dir/f'lts-census-{aid}.zip'
        if aid==18285441325:f=archive_dir/'lts-bcensus-20261230.zip'
        raw=f.read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            verdict=z.read('verdicts.jsonl'); done=z.read('done.tsv')
        rows=[parse_batch_line(line) for line in verdict.decode().splitlines() if line.strip()]
        relevant.update((p['pr'],p['head']) for p,ts in rows if epoch(START)<=epoch(ts)<epoch(END))
        staged.append((aid,verdict,done))
        manifest.append({'run':rid,'artifact':aid,'name':'bcensus','event':trigger,'created_at':created,'path':'.github/workflows/batch-check.yml','head_branch':'main','repo':REPO,'head_repo':REPO,'sha256':hashlib.sha256(raw).hexdigest(),'compressed_bytes':len(raw),'record_count':len(rows),'first_verdict':min((ts for _,ts in rows),default=None),'last_verdict':max((ts for _,ts in rows),default=None),'proof_path_marks':len(parse_done_tsv(done.decode()))})
    for aid,verdict,done in staged:
        (H/f'{aid}.jsonl').write_bytes(verdict)
        lines=[]
        for l in done.decode().splitlines():
            a=l.split('\t')
            if len(a)==4 and a[0].isdigit() and (int(a[0]),a[1]) in relevant and kind(a[3])=='proofs':lines.append(l)
        (H/f'{aid}.tsv').write_text('\n'.join(lines)+ ('\n' if lines else ''))
    (H/'archive_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')

def build():
    seed=json.loads((ROOT/'pilot.json').read_text()); events=seed['events']; seen=set()
    for pr,head,run,job,created,merged,commit,change,path,start,diff,timing,phases,accepted,end in json.loads((H/'individual_samples.json').read_text()):
        raw=f"{start} Current runner version: '2.338.2'\n{diff} {change}\t{path}\n{timing} check times: {phases}\n{accepted} accepted - kernel accepted; axioms within propext, Classical.choice, Quot.sound\n{end} ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/upload-artifact@v4. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/\n"
        (ROOT/'excerpts'/f'{job}.log').write_text(raw)
        events.extend([parse_check_log(raw,pr,head,job,run,1,created),publication(pr,head,commit,created,merged,path,change)])
    for pr,head,commit,created,merged,path,change in json.loads((H/'batch_publications.json').read_text()):events.append(publication(pr,head,commit,created,merged,path,change))
    for m in json.loads((H/'archive_manifest.json').read_text()):
        aid=m['artifact']; rid=m['run']; source=f'https://github.com/{REPO}/actions/runs/{rid}/artifacts/{aid}'
        for pr,head,t,path in parse_done_tsv((H/f'{aid}.tsv').read_text()):
            k=['batch-done',pr,head,path]; ident=identity('path_evidence',*k)
            if ident not in seen:events.append(event('path_evidence',t,{'pr':pr,'head':head,'path':path},source,k));seen.add(ident)
        for l in (H/f'{aid}.jsonl').read_text().splitlines():
            if not l.strip():continue
            p,ts=parse_batch_line(l)
            if not epoch(START)<=epoch(ts)<epoch(END):continue
            k=['batch',p['pr'],p['head'],ts,p['verdict'],p.get('merge')]; ident=identity('check',*k)
            if ident not in seen:events.append(event('check',ts,p,source,k));seen.add(ident)
        events.append(event('batch_archive',m['created_at'],{**m,'selection_since':START,'selection_until':END},source,[aid]))
    seed['scope'].update({'selection':'14 genuine rolling batch census archives with verdicts observed during all 24 hours of December 30 UTC; selected individual logs and PR publications. Not exhaustive and not a random sample. Two individual checks completed before the day but their matching merges occurred during it.','window_utc':'2026-12-30 00:00–24:00 UTC','history_window':{'since':START,'until':END},'full_population':False,'retrieval_date':'2026-12-31','sources':'GitHub batch census archive verdicts and matching done.tsv proof path marks, PR metadata, matching job log excerpts; archive digests and run IDs retained. Other checker and publication lanes incomplete.'})
    (ROOT/'history.json').write_text(json.dumps(seed,ensure_ascii=False,separators=(',',':'))+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archives',type=Path);a=p.parse_args()
    if a.archives:extract(a.archives)
    build()
