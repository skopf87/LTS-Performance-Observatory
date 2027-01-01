"""Descriptive pre/post marker comparison, explicitly not causal."""
import json,datetime as dt
from statistics import median
def compare(history,window=3):
    days={r['day']:r for r in history.get('days',[])}
    generated=history.get('generated_at')
    if not generated:return []
    today=dt.date.fromisoformat(generated[:10])
    out=[]
    for row in days.values():
        for marker in row.get('markers',[]):
            merge=dt.date.fromisoformat(marker['merged_at'][:10])
            def side(sign):
                dates=[(merge+dt.timedelta(days=sign*i)).isoformat() for i in range(1,window+1)]
                rows=[days[d] for d in dates if d in days and dt.date.fromisoformat(d)<today]
                checks=[r for r in rows if r.get('has_checks')]
                pubs=[r for r in rows if r.get('has_publications')]
                timed=[r['checker_seconds']['p50'] for r in rows if r.get('checker_seconds',{}).get('n',0)>0]
                return {'check_days':len(checks),'publication_days':len(pubs),'observed_accepted':sum(r['accepted_revisions'] for r in checks) if checks else None,'observed_publications':sum(r['publications'] for r in pubs) if pubs else None,'median_of_daily_checker_medians':median(timed) if timed else None,'timed_days':len(timed),'other_markers':[m['pr'] for r in rows for m in r.get('markers',[]) if m['pr']!=marker['pr']]}
            out.append({'pr':marker['pr'],'merge_day':merge.isoformat(),'before':side(-1),'after':side(1),'window_days':window})
    return sorted(out,key=lambda r:(r['merge_day'],r['pr']))
