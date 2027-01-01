"""Small public index. Keep benchmark combinations separate from individual PRs."""
import json
from pathlib import Path
from .performance_page import ROWS

ROOT = Path(__file__).resolve().parents[1]


def catalogue(data):
    inventory = json.loads((ROOT / 'benchmarks/inventory.json').read_text())
    merged = json.loads((ROOT / 'benchmarks/merged-infra.json').read_text())
    prs = {}
    for item in inventory['rows'] + merged:
        key = str(item['pr'])
        prs[key] = dict(id=key, title=item['title'], state=item.get('state', 'merged'),
                        area=item.get('area', prs.get(key, {}).get('area', 'Infrastructure')),
                        author=item.get('author', ''), date=item.get('date', ''), tests=[])
    for key, title, metric, before, after, unit, pct, method, status, run, note in ROWS:
        group = '+' in key
        entry = prs.setdefault(key, dict(id=key, title=title, state='Combined' if group else 'Unknown',
                                         area='Pipeline', author='', date='', tests=[]))
        grade = {'Validated component': 'A' if method == 'Real Mathlib' else 'B',
                 'Conditional benefit': 'A', 'Preliminary': 'C'}.get(status, '')
        entry['tests'].append(dict(title=title, metric=metric, before=before, after=after,
                                   unit=unit, pct=pct, method=method, status=status,
                                   run=int(run), note=note, grade=grade))

    latest = {}
    for x in sorted(data.get('reports', []), key=lambda x: int(x['run'])):
        r = x['report']
        if r.get('evidence') == 'exact_merged_revision_component' and r.get('status') == 'completed':
            latest[str(r['pr'])] = (int(x['run']), r)
    for key, (run, r) in latest.items():
        if key not in prs:
            continue
        t = r.get('timings') or {}
        pct = t.get('median_paired_reduction_pct')
        # Only reviewed, equivalent workloads qualify. CI suites may differ by revision.
        eligible = (key in {'334482','404741','299200','336571'} and r.get('correctness')
                    and t.get('pairs', 0) >= 5 and pct is not None and pct > 0)
        prs[key]['tests'].insert(0, dict(
            title='Merge vs first parent', metric='Runtime' if t else 'Behavior',
            before=t.get('baseline_median_s'), after=t.get('treatment_median_s'),
            unit='s', pct=pct, method='Exact merge · controlled test',
            status='Validated component' if eligible else 'Measured',
            run=run, note=' '.join(str(r.get(k, '')) for k in ('correctness','limitations')),
            grade='B' if eligible else ''))
    return dict(asOf=inventory['observed_date'], entries=list(prs.values()))


def render():
    data = catalogue(json.loads((ROOT / 'dashboard/benchmark-results.json').read_text()))
    history = json.loads((ROOT / 'dashboard/history.json').read_text())
    data['days'] = [[d['day'], d.get('ci_minutes')] for d in history.get('days', [])[-7:]]
    return (ROOT / 'dashboard/explorer.html').read_text().replace(
        '__CATALOGUE__', json.dumps(data, allow_nan=False).replace('<', r'\u003c'))
