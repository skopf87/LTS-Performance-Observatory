"""Versioned event store and source parsers; Python 3.10+, standard library only."""
import datetime as dt
import hashlib
import json
import math
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

UTC = dt.timezone.utc
SHA = re.compile(r'^[0-9a-f]{40}$')
FILE = re.compile(r'^(proofs|reductions|statements)/[A-Za-z0-9_.\x27-]+\.lean$')
STAMP = re.compile(r'^\ufeff?(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\s+(.*)$')
PHASE = re.compile(r'([a-z][a-z0-9_]*)=(\d+(?:\.\d+)?)')
PHASES = ('lint','lintread','prepare','stage','build','lean','audit')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, category TEXT NOT NULL, ts TEXT NOT NULL,
 payload TEXT NOT NULL, source TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS event_time ON events(category,ts);
CREATE TABLE IF NOT EXISTS imports (
 key TEXT PRIMARY KEY, ts TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
'''

def instant(v):
    if isinstance(v, (int,float)) and not isinstance(v,bool):
        d=dt.datetime.fromtimestamp(v,UTC)
    else:
        d=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timestamp needs an explicit timezone')
    return d.astimezone(UTC).isoformat(timespec='microseconds').replace('+00:00','Z')

def epoch(v): return dt.datetime.fromisoformat(instant(v).replace('Z','+00:00')).timestamp()
def now(): return instant(dt.datetime.now(UTC))
def sha(v): return isinstance(v,str) and bool(SHA.fullmatch(v))
def kind(path): return path.split('/')[0] if isinstance(path,str) and FILE.fullmatch(path) else 'unknown'
def identity(*parts): return hashlib.sha256(json.dumps(parts,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def connect(path):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(p); db.row_factory=sqlite3.Row; db.executescript(SCHEMA); return db

def insert(db, category, ts, payload, source, key):
    # Never overwrite previously recorded evidence silently.
    raw=json.dumps(payload,sort_keys=True,ensure_ascii=False,allow_nan=False)
    return db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)',(identity(category,*key),category,instant(ts),raw,source)).rowcount

def status(db,key,state,detail):
    db.execute('INSERT INTO imports VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET ts=excluded.ts,status=excluded.status,detail=excluded.detail',(key,now(),state,str(detail)[:1500]))

def done(db,key):
    r=db.execute('SELECT status FROM imports WHERE key=?',(key,)).fetchone(); return bool(r and r[0]=='ok')

def load_seed(db, path):
    seed=json.loads(Path(path).read_text()); count=0
    for e in seed['events']:
        count+=insert(db,e['category'],e['ts'],e['payload'],e['source'],e['key'])
    db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('seed_scope',json.dumps(seed['scope'])))
    db.commit(); return count

def parse_check_log(text,pr,head,job,run,attempt,created=None):
    """Only exact emitted lines, not workflow command echoes or fixture snippets.
    Single-file workflow identity is attached by caller; never infer type from PR title.
    """
    records=[]; phases=[]; verdicts=[]; paths=[]
    for line in text.splitlines():
        m=STAMP.match(line)
        if not m: continue
        ts=instant(m[1]); msg=m[2]
        records.append(ts)
        if msg.startswith('check times:'):
            pairs=PHASE.findall(msg[len('check times:'):]); p={k:float(v) for k,v in pairs}
            if 'total' in p and math.isfinite(p['total']) and all(math.isfinite(x) and x>=0 for x in p.values()): phases.append(p)
        v=re.fullmatch(r'(accepted|rejected|fault) - (.*)',msg)
        if v: verdicts.append((ts,v[1],v[2]))
        f=re.fullmatch(r'([AM])\t([^\t]+)',msg)
        if f and FILE.fullmatch(f[2]): paths.append((f[1],f[2]))
    paths=list(dict.fromkeys(paths)); unique=len(paths)==1
    if not records: raise ValueError('no timestamped log records')
    payload={'pr':pr,'head':head if sha(head) else None,'job':job,'run':run,'attempt':attempt,
        'path':paths[0][1] if unique else None,'change':paths[0][0] if unique else None,
        'checker':'individual','created_at':created,'job_started_at':records[0],'job_ended_at':records[-1],
        'job_log_span_s':round(epoch(records[-1])-epoch(records[0]),6),
        'phases':phases[0] if len(phases)==1 else None,'verdict':'unknown','reason':None}
    if len(verdicts)==1:
        ts,payload['verdict'],payload['reason']=verdicts[0]
    else: ts=records[-1]
    return {'category':'check','ts':ts,'payload':payload,'source':f'https://github.com/lefttosolve2/open-math-agents/actions/runs/{run}/job/{job}', 'key':['individual',job,attempt]}

def parse_done_tsv(text):
    """Upstream done.tsv: PR, head, completion epoch, optional mark.
    Only an actual proofs/ path in the fourth field is type evidence.
    A 'failed' or 'fault' mark is not a file identity.
    """
    out=[]
    for line in text.splitlines():
        a=line.split('\t')
        if len(a)==4 and a[0].isdigit() and int(a[0])>0 and sha(a[1]) and a[2].isdigit() and kind(a[3])=='proofs':
            out.append((int(a[0]),a[1],int(a[2]),a[3]))
    return out

def parse_batch_line(line):
    p=json.loads(line)
    if not isinstance(p,dict) or not isinstance(p.get('pr'),int) or isinstance(p['pr'],bool) or p['pr']<=0 or not sha(p.get('head')) or p.get('verdict') not in ('accepted','rejected','fault') or not isinstance(p.get('t'),int):
        raise ValueError('invalid batch verdict schema')
    # "kind" is catalogue target kind, not file type. Never infer proof from it.
    return {'pr':p['pr'],'head':p['head'],'merge':p.get('merge'),'path':None,'problem':p.get('problem'),'target_kind':p.get('kind'),'verdict':p['verdict'],'reason':p.get('reason'),'checker':'remote' if p.get('checker')=='remote' else 'batch','env_commit':p.get('env_commit'),'rechecked':bool(p.get('rechecked')),'phases':None},instant(p['t'])

def quantile(values,p):
    a=sorted(v for v in values if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v))
    if not a: return None
    n=(len(a)-1)*p; i=int(n); return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(n-i)

def stats(a):
    a=[v for v in a if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>=0]
    return {'n':len(a),**{k:round(quantile(a,p),3) if a else None for k,p in [('p50',.5),('p75',.75),('p90',.9),('p95',.95),('p99',.99)]}}

def read_events(db):
    return [{'id':r['id'],'category':r['category'],'ts':r['ts'],'payload':json.loads(r['payload']),'source':r['source']} for r in db.execute('SELECT * FROM events ORDER BY ts,id')]

def snapshot(db):
    events=read_events(db); checks=[e for e in events if e['category']=='check']; pubs=[e for e in events if e['category']=='publication'];
    paths=defaultdict(set)
    for e in checks+pubs+[e for e in events if e['category']=='path_evidence']:
        p=e['payload'];
        if sha(p.get('head')) and p.get('pr') and kind(p.get('path'))!='unknown': paths[(p['pr'],p['head'])].add(p['path'])
    # Resolve batch single-file paths only with exact matching PR + head, not titles.
    for e in checks:
        p=e['payload']; found=paths[(p.get('pr'),p.get('head'))]
        if not p.get('path') and len(found)==1 and sha(p.get('head')): p['path']=next(iter(found))
    # Two evidence paths for the same landing can be combined only by exact commit/path.
    pubs_by={}
    for e in pubs:
        p=e['payload']; key=(p.get('commit'),p.get('path')) if sha(p.get('commit')) else ('unlinked',e['id'])
        old=pubs_by.get(key)
        if old is None or (p.get('timestamp_basis')=='github_pr_merge' and old['payload'].get('timestamp_basis')!='github_pr_merge'): pubs_by[key]=e
    pubs=sorted(pubs_by.values(),key=lambda x:x['ts'])
    groups=defaultdict(list)
    for e in checks:
        p=e['payload']
        if sha(p.get('head')) and p.get('pr') and kind(p.get('path'))=='proofs' and p.get('verdict') in ('accepted','rejected'):
            groups[(p['pr'],p['head'],p['path'])].append(e)
    revisions=[]; conflicts=0
    for key,es in groups.items():
        outcomes={e['payload']['verdict'] for e in es}; conflict=len(outcomes)>1; conflicts+=int(conflict)
        first=min(es,key=lambda x:x['ts']); accepted=min((e for e in es if e['payload']['verdict']=='accepted'),key=lambda x:x['ts'],default=None)
        revisions.append({'pr':key[0],'head':key[1],'path':key[2],'first_definitive_at':first['ts'],'accepted_at':accepted['ts'] if accepted and not conflict else None,'conflict':conflict,'verdict':next(iter(outcomes)) if not conflict else 'conflict','checker':first['payload']['checker'],'source':first['source']})
    revisions.sort(key=lambda r:r['first_definitive_at'])
    proofchecks=[e for e in checks if kind(e['payload'].get('path'))=='proofs']; timed=[e for e in proofchecks if e['payload'].get('phases') and e['payload'].get('verdict') in ('accepted','rejected')];
    accepted_proofs=[r for r in revisions if r['verdict']=='accepted']
    # Only match a merge if PR, exact head and path all agree; never match by title/path alone.
    indexed={(e['payload'].get('pr'),e['payload'].get('head'),e['payload'].get('path')):e for e in pubs if e['payload'].get('pr') and sha(e['payload'].get('head'))}
    created_index={}
    for e in checks:
        p=e['payload']
        if p.get('created_at'):created_index.setdefault((p.get('pr'),p.get('head')),p['created_at'])
    links=[]
    for r in accepted_proofs:
        e=indexed.get((r['pr'],r['head'],r['path']))
        if not e or epoch(e['ts'])<epoch(r['accepted_at']): continue
        created=created_index.get((r['pr'],r['head'])) or e['payload'].get('created_at')
        links.append({'pr':r['pr'],'path':r['path'],'head':r['head'],'accepted_at':r['accepted_at'],'published_at':e['ts'],'created_at':created,'accept_to_merge_s':round(epoch(e['ts'])-epoch(r['accepted_at']),3),'submit_to_accept_s':round(epoch(r['accepted_at'])-epoch(created),3) if created else None,'submit_to_merge_s':round(epoch(e['ts'])-epoch(created),3) if created else None})
    # Observed hourly coverage is not a completeness assertion. Keep distinct
    # raw verdict events separate from proof-identified accepted revisions.
    hours=defaultdict(lambda:{'batch_records':0,'untyped_batch_records':0,'individual_records':0,'remote_records':0,'accepted_proof_revisions':0,'proof_publications':0})
    def hour(ts):return ts[:13]+':00:00Z'
    for e in checks:
        p=e['payload']; h=hours[hour(e['ts'])]; lane=p.get('checker')
        if lane in ('batch','remote'):
            h['batch_records']+=1
            h['untyped_batch_records']+=int(kind(p.get('path'))=='unknown')
            h['remote_records']+=int(lane=='remote')
        elif lane=='individual':h['individual_records']+=1
    for r in accepted_proofs:hours[hour(r['accepted_at'])]['accepted_proof_revisions']+=1
    for e in pubs:
        if kind(e['payload'].get('path'))=='proofs':hours[hour(e['ts'])]['proof_publications']+=1
    coverage=[{'hour':h,**v,'complete':False} for h,v in sorted(hours.items())]
    meta=db.execute("SELECT value FROM meta WHERE key='seed_scope'").fetchone()
    return {'schema_version':2,'generated_at':now(),'scope':{'coverage':'partial','reason':'Bounded imports and rolling census records; full individual, site, remote and publication coverage not established. Counts are observed only, not platform rates.','seed':json.loads(meta[0]) if meta else None},'checks':checks,'hourly_coverage':coverage,'batch_archives':[e for e in events if e['category']=='batch_archive'],'ci_jobs':[e for e in events if e['category']=='ci_job'],'publications':pubs,'revisions':revisions,'links':links,'quality':{'unknown_path_checks':sum(kind(e['payload'].get('path'))=='unknown' for e in checks),'unknown_verdict_checks':sum(e['payload'].get('verdict')=='unknown' for e in checks),'conflicting_revisions':conflicts,'timed_proof_attempts':len(timed),'observed_proof_attempts':len(proofchecks),'batch_fault_records_are_not_all_attempts':True},'imports':[dict(r) for r in db.execute('SELECT * FROM imports ORDER BY ts DESC LIMIT 200')], 'summary':{'checked_revisions':sum(not r['conflict'] for r in revisions),'verified_revisions':len(accepted_proofs),'proof_publications':sum(kind(e['payload'].get('path'))=='proofs' for e in pubs),'checker_seconds':stats([e['payload']['phases']['total'] for e in timed]),'accept_to_merge_seconds':stats([l['accept_to_merge_s'] for l in links])}}
