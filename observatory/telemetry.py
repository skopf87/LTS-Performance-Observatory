"""Phase 9: bounded historical and incremental upstream telemetry.
Only public GitHub reads; the state database is retained as a workflow artifact.
No claim of complete platform coverage.
"""
import datetime as dt, json, os, pathlib, sqlite3, sys, re, time
from .core import UTC,instant,epoch,now,connect,load_seed,read_events,snapshot,insert,status,done,kind,sha,stats
from .collector import Client,Budget,BASE,REPO,collect_individual,collect_ci,collect_pr,import_batch_zip,trusted_batch_run
ROOT=pathlib.Path(__file__).resolve().parents[1]
LANES=('batch-check','check-proof','test')
MARKERS=(344302,338047,334482,336571,411750,342327,188696,411314,404741,328742,331403,331051,219669,405176,332531,299200,224814,411024,411579,329372,407911,407913,162891,161905,164271,311061,401590,188728)
def meta(db,key,default):
    r=db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
    return json.loads(r[0]) if r else default
def put(db,key,value):
    db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(key,json.dumps(value,ensure_ascii=False)));db.commit()
def datekeys(today,n=30):
    return [(today-dt.timedelta(days=i)).isoformat() for i in range(n)]
def window(day):
    d=dt.date.fromisoformat(day)
    return day+'T00:00:00Z',d.isoformat()+'T23:59:59Z'
def trusted(run,lane):
    return run.get('repository',{}).get('full_name')==REPO and run.get('path','').split('@')[0]=='.github/workflows/'+lane+'.yml'
def err(e):
    return (type(e).__name__+': '+str(e))[:240]
def brief(run):
    return {k:run.get(k) for k in ('id','run_attempt','status','conclusion','created_at','updated_at','html_url')}
def collect_one_batch(db,c,run):
    if not trusted_batch_run(run):raise ValueError('untrusted batch run')
    rid=run['id']
    data=c.get(BASE+f'/actions/runs/{rid}/artifacts',{'per_page':100})
    candidates=[a for a in data.get('artifacts',[]) if re.fullmatch(r'bcensus|bv-\d+',a.get('name',''))]
    candidates.sort(key=lambda a:(a['name']!='bcensus',a.get('id',0)))
    if not candidates:raise ValueError('no supported batch artifact')
    # One census, or one shard when no census exists. Deliberately partial.
    a=candidates[0];aid=a['id'];key=f'artifact:{aid}'
    if done(db,key):return {'artifact':aid,'state':'already imported'}
    if a.get('expired'):status(db,key,'expired','artifact expired');db.commit();return {'artifact':aid,'state':'expired'}
    cap=40*1024*1024 if a['name']=='bcensus' else 16*1024*1024
    if a.get('size_in_bytes',0)>cap:raise ValueError('artifact exceeds cap')
    raw=c.get(BASE+f'/actions/artifacts/{aid}/zip',binary=True,limit=cap)
    # Listing is attached to a trusted run. GitHub must report the same run in artifact metadata.
    r=import_batch_zip(db,raw,run,a)
    return {'artifact':aid,'state':'imported','rows':r['rows'],'name':a['name']}
def scan_day(db,c,day,lane,refresh=False,with_samples=True,listing_cache=None):
    key=f'{day}:{lane}';state=meta(db,'phase9_days',{})
    old=state.get(key,{})
    if not refresh and old.get('listed_at') and old.get('sample_status') in ('imported','already imported','no completed run','expired'):return
    if c.remaining<2:return
    entry=dict(old);entry.update(day=day,lane=lane,attempted_at=now())
    lo,hi=window(day)
    try:
        # Metadata is a bounded latest-20 sample; total_count is GitHub's reported
        # run count for the creation-date filter, NOT completed proof count.
        if listing_cache is not None and key in listing_cache:data=listing_cache[key]
        else:
            data=c.get(BASE+f'/actions/workflows/{lane}.yml/runs',{'created':lo+'..'+hi,'per_page':20,'page':1})
            if listing_cache is not None:listing_cache[key]=data
        runs=[r for r in data.get('workflow_runs',[]) if trusted(r,lane)]
        entry.update(listed_at=now(),reported_run_count=data.get('total_count'),listed_runs=len(runs),completed_in_sample=sum(r.get('status')=='completed' for r in runs),source=f'https://github.com/{REPO}/actions/workflows/{lane}.yml',sample_status='metadata only')
        completed=[r for r in runs if r.get('status')=='completed']
        if not completed:entry['sample_status']='no completed run'
        elif with_samples and c.remaining>=6:
            # One selected completed run per lane/day/refresh, newest first.
            selected=completed[0]
            entry['sample_run']=brief(selected)
            if lane=='batch-check':
                result=collect_one_batch(db,c,selected);entry['sample_status']=result['state'];entry['sample_result']=result
            elif lane=='check-proof':
                collect_individual(db,c,selected);entry['sample_status']='imported' if done(db,f"run:{selected['id']}:{selected.get('run_attempt',1)}") else 'partial'
            else:
                collect_ci(db,c,selected);entry['sample_status']='imported'
        entry.pop('error',None)
    except Exception as e:
        entry['error']=err(e);entry['sample_status']='partial' if entry.get('listed_at') else 'unavailable'
        if isinstance(e,Budget):c.remaining=0
    state[key]=entry;put(db,'phase9_days',state)
def marker_scan(db,c):
    markers=meta(db,'phase9_markers',{})
    # Limit each pass; refresh known open states after 24 h, retain known merges.
    todo=[p for p in MARKERS if str(p) not in markers or (not markers[str(p)].get('merged_at') and time.time()-epoch(markers[str(p)]['checked_at'])>86400)]
    for p in todo[:6]:
        if c.remaining<5:break
        try:
            r=c.get(BASE+f'/pulls/{p}')
            markers[str(p)]={'pr':p,'title':str(r.get('title',''))[:180],'merged_at':r.get('merged_at') if r.get('merged') else None,'checked_at':now(),'source':f'https://github.com/{REPO}/pull/{p}'}
        except Exception as e:
            status(db,f'marker:{p}','partial',err(e));db.commit()
            if isinstance(e,Budget):c.remaining=0
            break
    put(db,'phase9_markers',markers)
def commit_files(db,c,commit):
    """Walk main's first parents, using REST commit file lists. Timestamp is a
    committer-time proxy; do not identify a publication with a PR without evidence."""
    cid=commit.get('sha');parents=commit.get('parents',[])
    if not sha(cid) or not parents or not sha(parents[0].get('sha')):raise ValueError('invalid first-parent commit')
    ts=commit.get('commit',{}).get('committer',{}).get('date')
    if not ts:raise ValueError('missing commit timestamp')
    key=f'phase9-commit:{cid}'
    if done(db,key):return parents[0]['sha'],ts,True
    files=list(commit.get('files',[]))
    # First response is explicitly requested at 100 files. Bound unusually
    # large commits; never mark truncated file inventories as complete.
    complete=len(files)<100
    page=2
    while not complete and page<=5 and c.remaining>1:
        r=c.get(BASE+f'/commits/{cid}',{'per_page':100,'page':page})
        f=r.get('files',[]);files.extend(f);complete=len(f)<100;page+=1
    for f in files:
        path=f.get('filename');st=f.get('status')
        if kind(path)=='unknown' or st not in ('added','modified','renamed','copied'):continue
        p={'commit':cid,'path':path,'change':st,'pr':None,'head':None,'timestamp_basis':'github_first_parent_committer_time_proxy'}
        insert(db,'publication',ts,p,f'https://github.com/{REPO}/commit/{cid}',[cid,path,'git'])
    status(db,key,'ok' if complete else 'partial',f'{len(files)} commit file entries; REST first-parent walk; timestamp proxy')
    db.commit();return parents[0]['sha'],ts,complete
def publication_scan(db,c,cutoff):
    """Resume a backward walk while independently visiting the newest tip.
    Persist each cursor after a successful step; no side-branch traversal."""
    state=meta(db,'phase9_publication_cursor',{})
    if c.remaining<4:return
    try:
        tip=c.get(BASE+'/commits/main',{'per_page':100,'page':1})
        head=tip.get('sha')
        if not sha(head):raise ValueError('invalid main tip')
        if not state.get('last_tip'):
            state['backfill_next']=head
            state['last_tip']=head
        # Continue a previous catch-up if one is incomplete. Keep its target.
        if head!=state.get('last_tip') and not state.get('recent_next'):
            state['recent_next']=head;state['recent_stop']=state.get('last_tip');state['recent_tip']=head
        put(db,'phase9_publication_cursor',state)
        for lane,limit in [('recent',8),('backfill',16)]:
            cursor=lane+'_next'
            for _ in range(limit):
                cid=state.get(cursor)
                if not cid or c.remaining<4:break
                if lane=='recent' and cid==state.get('recent_stop'):
                    state['last_tip']=state.get('recent_tip');state.pop(cursor,None);break
                r=tip if cid==head else c.get(BASE+f'/commits/{cid}',{'per_page':100,'page':1})
                ts=r.get('commit',{}).get('committer',{}).get('date')
                if not ts:raise ValueError('missing commit date')
                if epoch(ts)<epoch(cutoff):
                    state.pop(cursor,None)
                    if lane=='backfill':state['backfill_reached_cutoff']=ts
                    else:state['last_tip']=state.get('recent_tip')
                    break
                parent,ts,complete=commit_files(db,c,r)
                state[cursor]=parent
                state[lane+'_oldest_visited']=ts
                state['visited_steps']=state.get('visited_steps',0)+1
                state['partial_file_commits']=state.get('partial_file_commits',0)+int(not complete)
                put(db,'phase9_publication_cursor',state)
        state.pop('error',None)
    except Exception as e:
        state['error']=err(e)
        if isinstance(e,Budget):c.remaining=0
    put(db,'phase9_publication_cursor',state)
def aggregate(snap,days,markers,cursor,calendar,collection):
    # Missing observations remain null; an observed day may contain zero observed
    # accepted revisions, but that is never a statement about platform activity.
    out={d:{'day':d,'raw_verdicts':0,'accepted_revisions':0,'rejected_revisions':0,'publications':0,'new_proofs':0,'replacement_proofs':0,'checker_times':[],'merge_times':[],'ci_minutes':0,'ci_jobs':0,'lanes':{},'markers':[]} for d in calendar}
    for e in snap['checks']:
        d=e['ts'][:10]
        if d not in out:continue
        r=out[d];p=e['payload'];r['raw_verdicts']+=1
        if kind(p.get('path'))=='proofs' and p.get('verdict') in ('accepted','rejected') and isinstance(p.get('phases'),dict) and isinstance(p['phases'].get('total'),(int,float)):r['checker_times'].append(p['phases']['total'])
    for e in snap['revisions']:
        if e['conflict']:continue
        t=e.get('accepted_at') if e['verdict']=='accepted' else e.get('first_definitive_at')
        if t and t[:10] in out:
            key='accepted_revisions' if e['verdict']=='accepted' else 'rejected_revisions'
            out[t[:10]][key]+=1
    for e in snap['publications']:
        if e['ts'][:10] not in out or kind(e['payload'].get('path'))!='proofs':continue
        r=out[e['ts'][:10]];r['publications']+=1
        r['new_proofs']+=int(e['payload'].get('change') in ('A','added'));r['replacement_proofs']+=int(e['payload'].get('change') in ('M','modified'))
    for e in snap['links']:
        d=e['published_at'][:10]
        if d in out and e.get('accept_to_merge_s') is not None:out[d]['merge_times'].append(e['accept_to_merge_s'])
    for e in snap['ci_jobs']:
        d=e['ts'][:10]
        if d in out:out[d]['ci_jobs']+=1;out[d]['ci_minutes']+=e['payload'].get('duration_s',0)/60
    for e in days.values():
        if e['day'] in out:out[e['day']]['lanes'][e['lane']]=e
    for m in markers.values():
        if m.get('merged_at') and m['merged_at'][:10] in out:out[m['merged_at'][:10]]['markers'].append(m)
    for r in out.values():
        r['checker_seconds']=stats(r.pop('checker_times'));r['accept_to_merge_seconds']=stats(r.pop('merge_times'))
        r['has_checks']=r['raw_verdicts']>0
        r['has_publications']=r['publications']>0
        r['has_ci']=r['ci_jobs']>0
        # Null for days without any evidence in that family.
        if not r['has_checks']:
            for k in ('raw_verdicts','accepted_revisions','rejected_revisions'):r[k]=None
        if not r['has_publications']:
            for k in ('publications','new_proofs','replacement_proofs'):r[k]=None
        if not r['has_ci']:r['ci_minutes']=None
    return {'generated_at':now(),'scope':'Observed lower bounds only; sampled run metadata and selected artifacts/logs; publication timestamps may be committer-time proxies. No causal inference or complete platform throughput.','days':[out[d] for d in sorted(out)],'publication_cursor':cursor,'collection':collection,'markers_checked':len(markers),'marker_candidates':len(MARKERS)}
def detail_export(db,dest,cutoff):
    # Preserve the full state artifact; publish a bounded recent-detail subset.
    small=sqlite3.connect(':memory:');small.row_factory=sqlite3.Row;db.backup(small)
    small.execute('DELETE FROM events WHERE ts<?',(instant(cutoff),))
    for cat,limit in [('check',3500),('publication',3500),('path_evidence',12000),('ci_job',800),('batch_archive',100)]:
        small.execute('DELETE FROM events WHERE category=? AND id NOT IN (SELECT id FROM events WHERE category=? ORDER BY ts DESC,id LIMIT ?)',(cat,cat,limit))
    s=snapshot(small);small.close()
    s['scope']['reason']+=' Recent detail view: at most 3,500 check and publication observations each, 800 CI jobs; use History for daily aggregates.'
    s['scope']['detail_cutoff']=cutoff
    for e in s['checks']:
        if isinstance(e['payload'].get('reason'),str):e['payload']['reason']=e['payload']['reason'][:300]
    template=(ROOT/'dashboard/template.html').read_text().replace('Historical pilot 0.2','Historical and incremental telemetry').replace('Snapshot generated locally.','Snapshot generated from bounded upstream collection.')
    raw=json.dumps(s,ensure_ascii=False,allow_nan=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    (dest/'index.html').write_text(template.replace('/*__SNAPSHOT__*/null',raw))
    (dest/'snapshot.json').write_text(json.dumps(s,ensure_ascii=False,allow_nan=False,separators=(',',':')))
def collect(state,dest):
    state.mkdir(parents=True,exist_ok=True);dest.mkdir(parents=True,exist_ok=True)
    db=connect(state/'observatory.sqlite')
    if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('invalid restored database')
    if not meta(db,'phase9_initialized',False):
        load_seed(db,ROOT/'data/history.json');put(db,'phase9_initialized',True)
    today=dt.datetime.now(UTC).date();calendar=datekeys(today);days=meta(db,'phase9_days',{})
    first=not days
    recent=calendar[:7] if first else calendar[:2]
    unlisted=[d for d in calendar[2:] if any(not days.get(f'{d}:{l}',{}).get('listed_at') for l in LANES)]
    retry=[d for d in calendar[2:] if d not in unlisted and any(days.get(f'{d}:{l}',{}).get('sample_status') in ('metadata only','partial','unavailable') and time.time()-epoch(days[f'{d}:{l}']['attempted_at'])>86400 for l in LANES)]
    older=unlisted+retry
    selected=list(dict.fromkeys(recent+([] if first else older[:2])))
    token=os.getenv('LTS_READ_TOKEN') or os.getenv('GITHUB_TOKEN')
    c=Client(80 if token else 40,token=token);c.token=token
    listing_cache={}
    cooldown=meta(db,'phase9_cooldown_until',0)
    if time.time()<cooldown:c.remaining=0
    # First pass metadata across the selected range, then selected source samples.
    for day in selected:
        for lane in LANES:
            scan_day(db,c,day,lane,refresh=day in calendar[:2],with_samples=False,listing_cache=listing_cache)
    marker_scan(db,c)
    cutoff=calendar[-1]+'T00:00:00Z'
    publication_scan(db,c,cutoff)
    for day in selected:
        for lane in LANES:
            if c.remaining<10:break
            scan_day(db,c,day,lane,refresh=day in calendar[:2],with_samples=True,listing_cache=listing_cache)
    # Enrich a few observed accepted revisions with exact merge evidence.
    for r in db.execute("SELECT payload FROM events WHERE category='check' ORDER BY ts DESC LIMIT 100"):
        if c.remaining<8:break
        p=json.loads(r[0]);pr=p.get('pr')
        if p.get('verdict')!='accepted' or not pr or done(db,f'pr:{pr}'):continue
        try:collect_pr(db,c,pr)
        except Exception as e:
            status(db,f'pr:{pr}','partial',err(e));db.commit()
            if isinstance(e,Budget):c.remaining=0
        break
    if c.cooldown_until:put(db,'phase9_cooldown_until',c.cooldown_until)
    # A rolling 30-day detail store; original checked-in pilot remains available.
    db.execute('DELETE FROM events WHERE ts<?',(instant(cutoff),));db.commit()
    days={k:v for k,v in meta(db,'phase9_days',{}).items() if v.get('day') in calendar};put(db,'phase9_days',days)
    collection={'requested_days':selected,'api_calls':c.calls,'remaining_budget':c.remaining,'auth_mode':'configured read token' if os.getenv('LTS_READ_TOKEN') else 'workflow token' if token else 'anonymous','initial_backfill':first,'request_cap':80 if token else 40,'upstream_transport':'REST GET only','git_transport_calls':0,'cooldown_until':max(cooldown,c.cooldown_until)}
    history=aggregate(snapshot(db),days,meta(db,'phase9_markers',{}),meta(db,'phase9_publication_cursor',{}),calendar,collection)
    (dest/'history.json').write_text(json.dumps(history,ensure_ascii=False,allow_nan=False,indent=2))
    from .history_page import render
    (dest/'history.html').write_text(render(history))
    detail_export(db,dest,calendar[6]+'T00:00:00Z')
    print(json.dumps({'collection':collection,'days_with_check_evidence':sum(r['has_checks'] for r in history['days']),'days_with_publication_evidence':sum(r['has_publications'] for r in history['days']),'days_with_run_metadata':sum(bool(r['lanes']) for r in history['days']),'markers_checked':history['markers_checked'],'publication_cursor':history['publication_cursor'],'lane_errors':[{'day':r['day'],'lane':r['lane'],'error':r['error']} for r in days.values() if 'error' in r]},indent=2))
    db.close()
def fallback(dest):
    db=connect(ROOT/'data/observatory.sqlite')
    s=snapshot(db);db.close()
    calendar=datekeys(dt.datetime.now(UTC).date())
    h=aggregate(s,{}, {},{},calendar,{'status':'historical seed only; automatic collection has not published an artifact'})
    from .history_page import render
    (dest/'history.json').write_text(json.dumps(h,indent=2));(dest/'history.html').write_text(render(h))
if __name__=='__main__':
    collect(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
