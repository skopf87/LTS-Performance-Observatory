"""Offline calibration from retained individual checker observations; not batch service durations."""
import json,re,statistics,sys,hashlib
from pathlib import Path
def extract(rows):
    out=[]
    for row in rows:
        m=re.search(r'(?:^|\s)total=(\d+(?:\.\d+)?)(?:\s|$)',row[12])
        if m:out.append({'pr':row[0],'head':row[1],'run':row[2],'job':row[3],'checker_seconds':float(m[1])})
    return out
def report(root):
    path=root/'data/history/individual_samples.json'
    rows=extract(json.loads(path.read_text()))
    if len({(r['pr'],r['head']) for r in rows})!=len(rows):raise ValueError('duplicate revision')
    times=sorted(r['checker_seconds'] for r in rows)
    # Census records are not multi-file batch durations. Timestamp differences
    # are not service times (parallel workers, cumulative overlapping archives).
    archives=sorted((root/'data/history').glob('*.jsonl'))
    verdicts=set();records=0;timed=0
    for p in archives:
        for line in p.read_text().splitlines():
            if not line.strip():continue
            r=json.loads(line);records+=1
            key=(r.get('pr'),r.get('head'),r.get('t'),r.get('verdict'),r.get('merge'))
            verdicts.add(key)
            if isinstance(r.get('phases'),dict) and isinstance(r['phases'].get('total'),(int,float)):timed+=1
    return {'scope':'selected individual check-proof checker phases only; not whole batch-pr service duration','source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'samples':rows,'n':len(times),'median_s':statistics.median(times),'min_s':min(times),'max_s':max(times),'archive_files':len(archives),'archive_raw_rows':records,'archive_distinct_verdict_keys':len(verdicts),'archive_rows_with_explicit_phase_total':timed,'batch_service_calibration':'unavailable from these sources; no timestamp-gap inference'}
if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]
    result=report(root);s=json.dumps(result,indent=2);print(s)
    if len(sys.argv)>1:Path(sys.argv[1]).write_text(s+'\n')
