"""Read trusted, allowlisted public benchmark artifacts; render offline HTML.
No artifact execution or extraction. Reports are data, not code.
"""
import json,html,io,zipfile,urllib.request,urllib.parse,os,pathlib,re,hashlib,sys
from .collector import SafeRedirect
from .actual_preflight import ROOT
REPO='skopf87/LTS-Performance-Observatory'
RUNS={
53033522384:('phase87.yml',{'scaling-summary':{'scaling-summary.json'}}),
53022901471:('phase86.yml',{f'pipeline-{s}':{f'pipeline-{s}.json'} for s in ('unrelated','mixed','shared')}),
53002179068:('worker-lean.yml',{f'worker-{s}':{f'worker-{s}.json'} for s in ('unrelated','mixed','shared')}),
52988388064:('phase8.yml',{'phase8-combined':{'phase8-combined.json'}}),
52982482317:('next-bench.yml',{'next-site':{'next-site.json'},'next-group':{'next-group.json'}}),
52984971249:('real-lean.yml',{'real-lean-results':{'real-lean-staging.json','real-lean-reuse.json','real-lean-cache.json'}}),
52986340612:('lean-next.yml',{'lean-next-duplicate':{'lean-next-duplicate.json'},'lean-next-slicing':{'lean-next-slicing.json'}}),
52978874559:('graph-diagnostic.yml',{}),
52981757805:('graph-shadow.yml',{}),
}
class API:
    def __init__(self):
        self.opener=urllib.request.build_opener(SafeRedirect());self.left=80
    def get(self,path,raw=False):
        if self.left<=0:raise ValueError('request budget')
        if not path.startswith('/repos/'+REPO+'/actions/'):raise ValueError('scope')
        self.left-=1;h={'Accept':'application/vnd.github+json','User-Agent':'lts-observatory-results'}
        if os.getenv('GITHUB_TOKEN'):h['Authorization']='Bearer '+os.environ['GITHUB_TOKEN']
        with self.opener.open(urllib.request.Request('https://api.github.com'+path,headers=h),timeout=30) as r:
            b=r.read(8*1024*1024+1)
        if len(b)>8*1024*1024:raise ValueError('byte cap')
        return b if raw else json.loads(b)
def unpack(raw,names):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        seen=set();rows=[]
        if len(z.infolist())>40:raise ValueError('archive member cap')
        for f in z.infolist():
            name=pathlib.PurePosixPath(f.filename).name
            if name not in names:continue
            if name in seen or f.file_size>1024*1024:raise ValueError('duplicate or oversized report')
            seen.add(name);data=z.read(f);r=json.loads(data)
            if not isinstance(r,dict) or not isinstance(r.get('evidence'),str):raise ValueError('report schema')
            rows.append((name,r,hashlib.sha256(data).hexdigest()))
        if seen!=names:raise ValueError('missing reports')
        return rows
def trusted(run,workflow):
    return run.get('head_branch')=='main' and run.get('event') in ('push','workflow_dispatch','schedule') and run.get('status')=='completed' and run.get('conclusion')=='success' and run.get('repository',{}).get('full_name')==REPO and run.get('head_repository',{}).get('full_name')==REPO and run.get('path','').split('@')[0]=='.github/workflows/'+workflow
def collect(api,runs,prior):
    rows={ (x['run'],x['name']):x for x in prior};errors=[]
    for rid,(workflow,artifacts) in runs.items():
        if not artifacts:continue
        try:
            run=api.get(f'/repos/{REPO}/actions/runs/{rid}')
            if not trusted(run,workflow):raise ValueError('run trust or completion gate')
            listing=api.get(f'/repos/{REPO}/actions/runs/{rid}/artifacts?per_page=100')
            if listing.get('total_count',0)>100:raise ValueError('artifact list cap')
            for name,expected in artifacts.items():
                if all((rid,n) in rows for n in expected):continue
                matches=[a for a in listing['artifacts'] if a['name']==name and not a['expired']]
                if len(matches)!=1:raise ValueError('missing/ambiguous artifact '+name)
                a=matches[0]
                for n,r,digest in unpack(api.get(f'/repos/{REPO}/actions/artifacts/{a["id"]}/zip',True),expected):
                    rows[rid,n]={'run':rid,'name':n,'artifact':a['id'],'sha256':digest,'head':run['head_sha'],'report':r}
        except Exception as e:errors.append({'run':rid,'error_type':type(e).__name__,'reason':str(e)[:200] if isinstance(e,ValueError) else 'request or parsing failed'})
    return sorted(rows.values(),key=lambda x:(x['run'],x['name'])),errors
def render(rows,errors):
    esc=lambda x:html.escape(str(x),quote=True)
    parts=['<!doctype html><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LTS benchmark evidence</title><style>:root{color-scheme:dark;background:#0e151d;color:#eaf1f8}*{box-sizing:border-box}body{font:15px/1.55 system-ui;max-width:1000px;margin:auto;padding:20px;color:#eaf1f8;background:#0e151d}article{background:#15202b;border:1px solid #2b3a49;padding:16px;margin:12px 0;border-radius:10px}p{color:#a9bacb}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;background:#0e151d;padding:12px;border-radius:6px;color:#eaf1f8}a,summary{color:#77b7ff}summary{cursor:pointer}a:focus-visible,summary:focus-visible{outline:2px solid #77b7ff;outline-offset:3px}@media(max-width:480px){body{padding:12px}article{padding:12px}}</style><h1>Benchmark evidence</h1><p>Imported reports, not production throughput. Blocked runs and incomplete coverage are explicit.</p><a href="index.html">Historical dashboard</a>']
    parts.append('<p>'+str(len(rows))+' reports; '+str(len(errors))+' import warnings.</p>')
    for x in rows:
        r=x['report'];parts.append('<article><h2>'+esc(x['name'])+'</h2><p>'+esc(r['evidence'])+' · '+esc(r.get('status','reported'))+'</p><a href="https://github.com/'+REPO+'/actions/runs/'+str(int(x['run']))+'">Source workflow</a><p>'+esc(r.get('limitations',r.get('correctness','See raw report')) )+'</p><details><summary>Raw report and provenance</summary><pre>'+esc(json.dumps(x,indent=2))+'</pre></details></article>')
    for e in errors:parts.append('<p>Import warning: '+esc(e)+'</p>')
    return '\n'.join(parts)
def main():
    out=ROOT/'dashboard/benchmark-results.json'
    prior=json.loads(out.read_text()).get('reports',[]) if out.exists() else []
    runs=dict(RUNS)
    if os.getenv('PHASE8_RUN_ID'):
        runs[int(os.environ['PHASE8_RUN_ID'])]=('phase8.yml',{'phase8-combined':{'phase8-combined.json'}})
    api=API()
    discovery_errors=[]
    for workflow,artifacts in [('merged-expansion.yml',{f'merged-{p}':{f'merged-{p}.json'} for p in (331051,336571,299200,342327)}),('merged-ci.yml',{f'merged-{p}':{f'merged-{p}.json'} for p in (331403,405176)}),('merged-infra.yml',{f'merged-{p}':{f'merged-{p}.json'} for p in (334482,404741,328742)}),('phase88.yml',{**{f'replay-{s}':{f'replay-{s}.json'} for s in ('low','median','high')},'replay-plan':{'replay-plan.json'}}),('phase87.yml',{'scaling-summary':{'scaling-summary.json'}}),('phase86.yml',{f'pipeline-{s}':{f'pipeline-{s}.json'} for s in ('unrelated','mixed','shared')}),('phase8.yml',{'phase8-combined':{'phase8-combined.json'}}),('worker-lean.yml',{f'worker-{s}':{f'worker-{s}.json'} for s in ('unrelated','mixed','shared')})]:
        try:
            listing=api.get(f'/repos/{REPO}/actions/workflows/{workflow}/runs?branch=main&status=success&per_page=3')
            for run in listing['workflow_runs']:
                if trusted(run,workflow):runs[run['id']]=(workflow,artifacts)
        except Exception as e:discovery_errors.append({'workflow':workflow,'error_type':type(e).__name__,'reason':'workflow discovery failed'})
    rows,errors=collect(api,runs,prior)
    errors.extend(discovery_errors)
    out.write_text(json.dumps({'reports':rows,'warnings':errors},indent=2)+'\n')
    (ROOT/'dashboard/results.html').write_text(render(rows,errors))
    print(json.dumps({'reports':len(rows),'warnings':errors},indent=2))
    return 1 if errors else 0
if __name__=='__main__':sys.exit(main())
