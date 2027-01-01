"""Render a compact, evidence-aware PR comparison from checked-in findings and imported reports."""
import json,html,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Values are median paired reductions unless explicitly labeled otherwise.
# Separate metric families; do not aggregate savings across different workloads.
ROWS=[
("329372","Mathlib metadata compaction","Storage",590.750130,28.506011,"MB",95.17,"Real Mathlib","Validated component",52984971249,"One pair; compressed Git metadata only."),
("407911 + 407913","Combined receipt processing","Runtime",9.4475,.8249,"s",91.29,"Actual patches","Validated component",52982482317,"Five pairs; external claim checks mocked."),
("407911","Receipt filtering","Runtime",14.384,.675,"s",95.31,"Actual patch","Validated component",52978114695,"150,000 receipts; isolated filtering."),
("407913","Receipt history","Runtime",9.4475,5.170,"s",45.27,"Actual patch","Validated component",52982482317,"Same workload as combined receipt comparison."),
("344302","Prerequisite reuse: dependency build","Runtime",10.508,3.340,"s",68.21,"Real Lean","Conditional benefit",52984971249,"Warm dependency build only; cache fill 32.46 s."),
("161905","Early duplicate rejection","Runtime",.550064,.069272,"s",87.36,"Actual current code","Already upstream",52986340612,"Reconstructed eager-copy baseline; one duplicate scenario."),
("162891","Selective staging","Runtime",.581766,.578585,"s",-.57,"Real Lean parser","Inconclusive",52984971249,"Paired reduction −0.57%; 10,002 → 2 files."),
("401590","Group rebase","Runtime",4.584,4.702,"s",-5.94,"Actual integration","Inconclusive",52982482317,"Whole correctness suite; paired result."),
("311061","Commit graph: original shallow patch","Runtime",6.486,6.596,"s",-1.14,"Actual code fixture","Blocked",52978874559,"No graph produced in truly shallow repository."),
("311061","Commit graph: complete-history alternative","Runtime",6.486,1.676,"s",73.87,"Actual code fixture","Blocked",52981757805,"Older routing decisions differ; not deployable."),
("188728","Git index batching","Runtime",15.180,.152,"s",99.0,"Synthetic mechanism","Preliminary",52974112117,"200k existing entries, 200 updates; original patch integration pending."),
("164271","Fetch slicing: first slice return","Simulation",1700,85,"sim s",95.0,"Simulated clock","Preliminary",52986340612,"Not network throughput; 7,600 references remain."),
("407911 + 407913","Combined serial workload (Phase 8.3)","Runtime",7.786959,.827196,"s",89.36,"Actual component fixture","Validated component",52988388064,"Includes additional identical local Git operations."),
]
def esc(x):return html.escape(str(x),quote=True)
def source(run):return 'https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/'+str(run)
def prlinks(ids):return ' + '.join('<a href="https://github.com/lefttosolve2/open-math-agents/pull/'+p.strip()+'">#'+p.strip()+'</a>' for p in ids.split('+'))
def render(data,history=None):
    rows=[list(r) for r in ROWS]
    # The latest successful matrix is shown separately from the warm component benchmark.
    workers=[]
    for x in data.get('reports',[]):
        r=x.get('report',{})
        if r.get('evidence')!='actual_upstream_store_real_lean_serial_workload' or r.get('status')!='completed':continue
        s=r.get('summary',{});a=s.get('baseline',{});b=s.get('reuse',{})
        if not all(isinstance(z.get('total_s'),(int,float)) and math.isfinite(z['total_s']) and z['total_s']>0 for z in (a,b)):continue
        workers.append((int(x['run']),r.get('scenario','unknown'),a,b,r))
    latest={}
    for w in sorted(workers):latest[w[1]]=w
    pipelines={}
    scaling=None
    replays={}
    for x in sorted(data.get('reports',[]),key=lambda x:int(x['run'])):
        r=x.get('report',{})
        if r.get('evidence')=='observed_path_shape_real_lean_replay' and r.get('status')=='completed':replays[r['scenario']]=(x['run'],r)
        if r.get('evidence')=='isolated_hosted_runner_scaling_fixture' and r.get('status')=='completed':scaling=(x['run'],r)
        if r.get('evidence')=='actual_receipt_and_real_lean_serial_pipeline_fixture' and r.get('status')=='completed':pipelines[r['scenario']]=(x['run'],r)
    out=['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PR performance comparison</title><style>:root{color-scheme:dark;background:#0e151d;color:#eaf1f8}*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui;background:#0e151d;color:#eaf1f8}main{max-width:1220px;margin:auto;padding:20px}a{color:#77b7ff}h1{font-size:clamp(23px,4vw,32px);margin:0}h2{font-size:19px}p,small{color:#a9bacb}.panel{background:#15202b;border:1px solid #2b3a49;border-radius:12px;padding:16px;margin:16px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}.kpi{font-size:30px;font-weight:650;color:#4ad3a6}.chartrow{display:grid;grid-template-columns:minmax(105px,230px) minmax(75px,1fr) 70px;gap:8px;align-items:center;margin:10px 0}.track{background:#233445;height:16px;border-radius:4px;overflow:hidden}.bar{height:100%;background:#4ad3a6}.bad{background:#e8a36e}.mutedbar{background:#7f91ac}.num{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:9px;border-bottom:1px solid #2b3a49;vertical-align:top}th{color:#a9bacb}input,select{background:#0e151d;color:#eaf1f8;border:1px solid #526478;border-radius:6px;padding:8px;font:inherit;max-width:100%}.filters{display:flex;flex-wrap:wrap;gap:12px}.merged-item{padding:10px 0;border-bottom:1px solid #2b3a49}.merged-item h3{font-size:15px;margin:6px 0}.merged-values{display:flex;flex-wrap:wrap;gap:12px}.merged-values span{font-size:12px;color:#a9bacb}.merged-values strong{display:block;color:#eaf1f8;font-size:15px}.tag{font-size:12px;color:#a9bacb}@media(max-width:480px){main{padding:12px}.panel{padding:12px}.chartrow{grid-template-columns:100px 1fr 58px;font-size:12px}}</style></head><body><main><h1>PR performance comparison</h1><p>Independently measured infrastructure changes · component evidence, not platform-wide savings.</p><p><a href="#merged-infra">Jump to merged infrastructure PRs</a></p><div class="grid"><section class="panel"><small>Receipt processing · <a href="https://github.com/lefttosolve2/open-math-agents/pull/407911">#407911</a> + <a href="https://github.com/lefttosolve2/open-math-agents/pull/407913">#407913</a></small><div class="kpi">91.29%</div><small>Runtime reduction · actual patches</small></section><section class="panel"><small>Mathlib archive · <a href="https://github.com/lefttosolve2/open-math-agents/pull/329372">#329372</a></small><div class="kpi">95.17%</div><small>Storage reduction · real Mathlib</small></section><section class="panel"><small>Warm prerequisite build · <a href="https://github.com/lefttosolve2/open-math-agents/pull/344302">#344302</a></small><div class="kpi">68.21%</div><small>Real Lean · excludes initial fill</small></section></div>']
    inventory=json.loads((ROOT/'benchmarks/merged-infra.json').read_text())
    measured={x['report']['pr']:(x['run'],x['report']) for x in sorted(data.get('reports',[]),key=lambda x:int(x['run'])) if x.get('report',{}).get('evidence')=='exact_merged_revision_component' and x['report'].get('status')=='completed'}
    out.append('<section class="panel" id="merged-infra"><h2>Merged infrastructure — exact before / after</h2><p>'+str(len(measured))+' independently tested / '+str(len(inventory))+' merged PRs. Exact first-parent comparisons; not production attribution.</p>')
    for item in inventory:
        pr=item['pr'];m=measured.get(pr)
        out.append('<article class="merged-item"><h3>'+prlinks(str(pr))+' · '+esc(item['title'])+'</h3>')
        if m:
            rid,r=m
            if r.get('timings'):
                t=r['timings'];pct=t['median_paired_reduction_pct']
                out.append('<div class="merged-values"><span>Before <strong>'+f'{t["baseline_median_s"]:.4f} s'+'</strong></span><span>After <strong>'+f'{t["treatment_median_s"]:.4f} s'+'</strong></span><span>Paired reduction <strong>'+f'{pct:+.2f}% '+'</strong></span></div>')
            if pr==334482 and r.get('rows'):
                z=r['rows'][0];out.append('<p>Local Git fetches: '+esc(z['before']['fetches'])+' → '+esc(z['after']['fetches'])+'</p>')
            if pr==404741 and r.get('rows'):
                z=r['rows'][0];out.append('<p>First-page eligibility checks: '+esc(z['before']['outputs'][0]['calls'])+' → '+esc(z['after']['outputs'][0]['calls'])+'</p>')
            if r.get('counts'):out.append('<p>Operation count: '+esc(r['counts']['before'])+' → '+esc(r['counts']['after'])+'</p>')
            if r.get('outcomes'):out.append('<p>Before exit code: '+esc(r['outcomes']['before']['rc'])+' · After: '+esc(r['outcomes']['after']['rc'])+'</p>')
            if pr==328742:out.append('<p>GraphQL changedFiles: present → omitted. No latency measurement.</p>')
            out.append('<p>'+esc(r.get('correctness',''))+' · <a href="'+source(rid)+'">Source run</a></p>')
            out.append('<details><summary>Scope and limitations</summary><p>'+esc(r.get('limitations',''))+'</p></details>')
        else:out.append('<p>Awaiting independent benchmark · '+esc(item['test'])+'</p>')
        out.append('</article>')
    out.append('</section>')
    out.append('<section class="panel"><h2>Measured runtime reductions</h2><p>Selected validated components only. Percentages are not additive. Different workloads and baselines.</p>')
    for row in rows:
        ids,label,metric,before,after,unit,pct,evidence,status,run,note=row
        if metric!='Runtime' or status not in ('Validated component','Conditional benefit','Already upstream'):continue
        out.append('<div class="chartrow"><span>'+prlinks(ids)+' · '+esc(label)+'</span><div class="track"><div class="bar" style="width:'+str(max(0,min(100,pct)))+'%"></div></div><strong class="num">'+f'{pct:.2f}%'+ '</strong></div>')
    out.append('</section><section class="panel"><h2>Mathlib compressed metadata · <a href="https://github.com/lefttosolve2/open-math-agents/pull/329372">#329372</a></h2><p>Actual Mathlib Git metadata, not entire hosted cache.</p>')
    for label,v in [('Before',590.750130),('After',28.506011)]:
        out.append('<div class="chartrow"><span>'+label+'</span><div class="track"><div class="bar '+('mutedbar' if label=='Before' else '')+'" style="width:'+str(v/590.750130*100)+'%"></div></div><strong class="num">'+f'{v:.2f} MB'+'</strong></div>')
    out.append('</section><section class="panel"><h2>Real Lean workload comparison · <a href="https://github.com/lefttosolve2/open-math-agents/pull/344302">#344302</a></h2><p>Total serial fixture runtime includes cache fill and fallback. Lower is better. Not production throughput.</p>')
    if not latest:out.append('<p>No workload matrix imported in this build. <a href="'+source(52988897536)+'">Source workflow</a>.</p>')
    for scenario,w in latest.items():
        rid,_,a,b,r=w;mx=max(a['total_s'],b['total_s'])
        out.append('<h3>'+esc(scenario.title())+'</h3>')
        for label,v in [('Baseline',a['total_s']),('Reuse',b['total_s'])]:
            out.append('<div class="chartrow"><span>'+label+'</span><div class="track"><div class="bar '+('mutedbar' if label=='Baseline' else 'bad' if v>a['total_s'] else '')+'" style="width:'+str(v/mx*100)+'%"></div></div><strong class="num">'+f'{v:.2f} s'+'</strong></div>')
        failures=sum(1 for z in r.get('rows',[]) if 'no source for' in z.get('overlay',{}).get('why',''))
        out.append('<p>Runtime change: '+f'{(b["total_s"]/a["total_s"]-1)*100:+.2f}%'+f' · unexpected source lookups: {failures} · <a href="{source(rid)}">Source run</a></p>')
    out.append('</section><section class="panel"><h2>Combined receipt and Lean pipeline · '+prlinks('407911 + 407913 + 344302')+'</h2><p>Four configurations, measured together on a serial fixture. Receipt batch and Lean checks have separate scope; not production throughput.</p>')
    if not pipelines:out.append('<p>Phase 8.6 measurements pending.</p>')
    for name,(rid,r) in pipelines.items():
        arms=r['summary'];mx=max(a['total_s'] for a in arms.values());out.append('<h3>'+esc(name.title())+'</h3>')
        for mode,a in arms.items():
            v=a['total_s'];out.append('<div class="chartrow"><span>'+esc(mode.title())+'</span><div class="track"><div class="bar" style="width:'+str(v/mx*100)+'%"></div></div><strong class="num">'+f'{v:.2f} s'+'</strong></div>')
        out.append('<p>Combined reduction: '+f'{r["total_reduction_pct"]:+.2f}%'+ ' · <a href="'+source(rid)+'">Source run</a></p>')
    out.append('</section><section class="panel"><h2>Isolated runner scaling (Phase 8.7)</h2><p>Fixed four-lane workload, independent hosted runners and caches; not same-host contention or production throughput.</p>')
    if scaling:
        rid,r=scaling;mx=max(a['makespan_s'] for a in r['summary'])
        for a in r['summary']:
            v=a['makespan_s'];out.append('<div class="chartrow"><span>'+esc(str(a['parallelism'])+' runners · '+a['arm'])+'</span><div class="track"><div class="bar" style="width:'+str(v/mx*100)+'%"></div></div><strong class="num">'+f'{v:.1f} s'+'</strong></div>')
        out.append('<p><a href="'+source(rid)+'">Source run</a> · '+esc(r['limitations'])+'</p>')
    else:out.append('<p>Measurements pending.</p>')
    out.append('</section><section class="panel"><h2>Historical path-shape replay (Phase 8.8)</h2><p>Observed reduction-path and verdict sequences, controlled Lean contents and synthetic receipt workload. Not representative production throughput.</p>')
    for name,(rid,r) in replays.items():
        arms=r['summary'];mx=max(a['total_s'] for a in arms.values());out.append('<h3>'+esc(name.title())+' overlap</h3>')
        for mode,a in arms.items():
            v=a['total_s'];out.append('<div class="chartrow"><span>'+esc(mode.title())+'</span><div class="track"><div class="bar" style="width:'+str(v/mx*100)+'%"></div></div><strong class="num">'+f'{v:.2f} s'+'</strong></div>')
        out.append('<p>Repeated reductions: '+esc(r['replay']['observed_repeated_reductions'])+' / 8 · <a href="'+source(rid)+'">Source run</a></p>')
    if not replays:out.append('<p>Measurements pending.</p>')
    from .operational_compare import compare
    out.append('</section><section class="panel"><h2>Operational context around merges</h2><p>Three full UTC days on each side, excluding merge day and current day. Observed lower bounds only; differences in coverage, workload and concurrent merges prevent causal attribution. Daily medians are not pooled.</p><div class="scroll"><table><thead><tr><th>PR / merge day</th><th>Check days before / after</th><th>Observed accepted before / after</th><th>Publication days before / after</th><th>Observed publications before / after</th><th>Other merge markers</th></tr></thead><tbody>')
    for r in compare(history or {}):
        a,b=r['before'],r['after'];fmt=lambda k:esc(str(a[k] if a[k] is not None else '—')+' / '+str(b[k] if b[k] is not None else '—'))
        out.append('<tr><td>'+prlinks(str(r['pr']))+' · '+esc(r['merge_day'])+'</td><td>'+fmt('check_days')+'</td><td>'+fmt('observed_accepted')+'</td><td>'+fmt('publication_days')+'</td><td>'+fmt('observed_publications')+'</td><td>'+esc(len(set(a['other_markers']+b['other_markers'])))+'</td></tr>')
    out.append('</tbody></table></div><p><a href="history.html">Coverage and source observations</a> · <a href="https://github.com/skopf87/LTS-Performance-Observatory/blob/main/docs/MAINTAINER-EVALUATION.md">Maintainer evaluation and priorities</a></p></section><section class="panel"><h2>All measured PR findings</h2><div class="filters"><label>Search <input id="q" placeholder="PR or optimization"></label><label>Metric <select id="metric"><option value="">All</option><option>Runtime</option><option>Storage</option><option>Simulation</option></select></label><label>Evidence status <select id="status"><option value="">All</option>'+''.join('<option>'+esc(s)+'</option>' for s in sorted({r[8] for r in rows}))+'</select></label></div><div class="scroll"><table><thead><tr><th>PR / optimization</th><th>Metric</th><th>Before</th><th>After</th><th>Reduction</th><th>Evidence / status</th><th>Scope</th></tr></thead><tbody id="findings">')
    for ids,label,metric,before,after,unit,pct,evidence,status,run,note in rows:
        out.append('<tr data-metric="'+esc(metric)+'" data-status="'+esc(status)+'"><td>'+prlinks(ids)+'<br>'+esc(label)+'</td><td>'+esc(metric)+'</td><td>'+f'{before:.3g} '+esc(unit)+'</td><td>'+f'{after:.3g} '+esc(unit)+'</td><td>'+f'{pct:+.2f}%'+ '</td><td>'+esc(evidence)+'<br><span class="tag">'+esc(status)+'</span></td><td>'+esc(note)+' <a href="'+source(run)+'">Run</a></td></tr>')
    out.append('</tbody></table></div><p>Reduction is a reported paired estimate, so it may differ from the ratio of rounded medians. Negative means slower. Simulated and storage metrics are not runtime speedups.</p></section><p><a href="benchmarks.html">Full PR inventory</a> · <a href="results.html">Raw imported reports</a> · <a href="https://github.com/skopf87/LTS-Performance-Observatory/blob/main/docs/BENCHMARK-RESULTS.md">Methodology and limitations</a></p></main><script>const q=document.getElementById("q"),m=document.getElementById("metric"),s=document.getElementById("status");function filter(){for(const r of document.querySelectorAll("#findings tr"))r.hidden=!(r.textContent.toLowerCase().includes(q.value.toLowerCase())&&(!m.value||r.dataset.metric===m.value)&&(!s.value||r.dataset.status===s.value));}q.addEventListener("input",filter);m.addEventListener("change",filter);s.addEventListener("change",filter);</script></body></html>')
    return '\n'.join(out)
def build():
    p=ROOT/'dashboard/benchmark-results.json'
    data=json.loads(p.read_text()) if p.exists() else {}
    h=ROOT/'dashboard/history.json'
    (ROOT/'dashboard/performance.html').write_text(render(data,json.loads(h.read_text()) if h.exists() else {}))
if __name__=='__main__':build()
