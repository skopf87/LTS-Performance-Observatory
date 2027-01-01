"""Bounded, GET-only GitHub REST collection and optional local first-parent import."""
import io,json,os,re,subprocess,time,urllib.error,urllib.parse,urllib.request,zipfile
from .core import *
REPO='lefttosolve2/open-math-agents'
API='https://api.github.com'

class Budget(Exception): pass
class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!='https' or not u.hostname: raise ValueError('non-HTTPS redirect refused')
        r=super().redirect_request(req,fp,code,msg,headers,newurl)
        if r and u.hostname!='api.github.com':
            for k in ('Authorization','authorization'): r.remove_header(k); r.unredirected_hdrs.pop(k,None)
        return r

class Client:
    def __init__(self,max_requests=100,token=None):
        self.remaining=max_requests; self.token=token or os.getenv('GITHUB_TOKEN') or os.getenv('GH_TOKEN'); self.opener=urllib.request.build_opener(SafeRedirect()); self.calls=0; self.cooldown_until=0
    def get(self,path,params=None,binary=False,limit=16*1024*1024):
        if self.remaining<=0: raise Budget('request budget exhausted')
        if not path.startswith('/repos/'+REPO+'/'): raise ValueError('only upstream repository GETs are allowed')
        url=API+path+('?' + urllib.parse.urlencode(params) if params else '')
        h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'lts-observatory/0.1'}
        if self.token: h['Authorization']='Bearer '+self.token
        self.remaining-=1;self.calls+=1
        try:
            with self.opener.open(urllib.request.Request(url,headers=h,method='GET'),timeout=30) as r:
                n=r.headers.get('X-RateLimit-Remaining');
                if n is not None and n.isdigit() and int(n)<5:
                    self.remaining=0;self.cooldown_until=self.cooldown(r.headers)
                data=r.read(limit+1)
                if len(data)>limit: raise ValueError('response exceeds byte cap')
                return data if binary else json.loads(data)
        except urllib.error.HTTPError as e:
            if e.code in (403,429):
                self.remaining=0;self.cooldown_until=self.cooldown(e.headers)
                raise Budget(f'GitHub refused or throttled requests (HTTP {e.code}); collection stopped until next eligible run') from None
            raise RuntimeError(f'HTTP {e.code} for {path}') from None
    @staticmethod
    def cooldown(headers):
        now=time.time();until=now+1800
        retry=headers.get('Retry-After','')
        reset=headers.get('X-RateLimit-Reset','')
        if retry.isdigit():until=max(until,now+int(retry))
        if reset.isdigit() and headers.get('X-RateLimit-Remaining')=='0':until=max(until,int(reset))
        return until
    def pages(self,path,params,key=None,max_pages=10):
        for page in range(1,max_pages+1):
            data=self.get(path,{**params,'per_page':100,'page':page}); rows=data[key] if key else data
            if not isinstance(rows,list): raise ValueError('unexpected list schema')
            yield from rows
            if len(rows)<100: return
        raise Budget('page cap reached; narrow the collection window')

BASE='/repos/'+REPO

def save_event(db,e): return insert(db,e['category'],e['ts'],e['payload'],e['source'],e['key'])

def collect_pr(db,c,pr):
    key=f'pr:{pr}'
    if done(db,key): return
    p=c.get(BASE+f'/pulls/{pr}')
    if not p.get('merged') or not p.get('merged_at') or p.get('base',{}).get('ref')!='main':
        status(db,key,'pending','not a confirmed main merge');db.commit();return
    head=p.get('head',{}).get('sha'); commit=p.get('merge_commit_sha'); rows=list(c.pages(BASE+f'/pulls/{pr}/files',{},max_pages=30))
    if p.get('changed_files')!=len(rows): raise ValueError('incomplete PR file inventory')
    for f in rows:
        path=f.get('filename'); st=f.get('status')
        if kind(path)=='unknown' or st not in ('added','modified','renamed','copied'): continue
        payload={'pr':pr,'head':head,'commit':commit,'path':path,'change':st,'timestamp_basis':'github_pr_merge','created_at':p.get('created_at')}
        insert(db,'publication',p['merged_at'],payload,p.get('html_url',f'https://github.com/{REPO}/pull/{pr}'),[commit,path] if sha(commit) else [pr,head,path])
    status(db,key,'ok',f'{len(rows)} files reconciled');db.commit()

def collect_individual(db,c,run):
    rid=run['id']; attempt=run.get('run_attempt',1); key=f'run:{rid}:{attempt}'
    title=run.get('display_title') or run.get('name') or ''
    m=re.fullmatch(r'check-proof #(\d+)',title)
    if not m: status(db,key,'unsupported','unrecognized run title');db.commit();return
    pr=int(m[1]);
    if done(db,key):
        # A previous pass might have exhausted its request budget before publication lookup.
        collect_pr(db,c,pr); return
    refs=[x for x in run.get('pull_requests',[]) if x.get('number')==pr]
    # Prefer GitHub PR association's head; don't assume run head is a PR head.
    head=refs[0].get('head',{}).get('sha') if len(refs)==1 else None
    if not sha(head):
        # Reconcile exact head against live PR only if run head equals current PR head.
        info=c.get(BASE+f'/pulls/{pr}'); candidate=info.get('head',{}).get('sha')
        if sha(candidate) and candidate==run.get('head_sha'): head=candidate
        created=info.get('created_at')
    else:
        created=None
    jobs=list(c.pages(BASE+f'/actions/runs/{rid}/attempts/{attempt}/jobs',{},'jobs'))
    checks=[j for j in jobs if j.get('name')=='check' and j.get('conclusion')!='skipped']
    if not checks: status(db,key,'ok','no executed individual check');db.commit();return
    if len(checks)!=1: raise ValueError('ambiguous check jobs')
    j=checks[0]; log=c.get(BASE+f"/actions/jobs/{j['id']}/logs",binary=True).decode('utf-8-sig',errors='replace')
    e=parse_check_log(log,pr,head,j['id'],rid,attempt,created)
    save_event(db,e);status(db,key,'ok','logged check imported');db.commit()
    try: collect_pr(db,c,pr)
    except Budget: raise
    except Exception as exc: status(db,f'pr:{pr}','error',exc);db.commit()

def trusted_batch_run(run):
    return (run.get('path','').split('@')[0]=='.github/workflows/batch-check.yml'
        and run.get('head_branch')=='main' and run.get('event') in ('schedule','workflow_dispatch','push')
        and run.get('repository',{}).get('full_name')==REPO and run.get('head_repository',{}).get('full_name')==REPO)


def import_batch_zip(db,raw,run,artifact,*,since=None,until=None):
    """Import actual batch artifacts, with explicit run provenance and bounded member reads.

    This is also the adapter used for connected GitHub downloads. The caller must
    obtain run/artifact metadata through GitHub, not trust metadata inside a ZIP.
    Only selected members are read; nothing is extracted or executed.
    """
    if not trusted_batch_run(run): raise ValueError('untrusted batch workflow run')
    rid=run['id']; aid=artifact['id']; name=artifact.get('name','')
    if artifact.get('workflow_run',{}).get('id')!=rid: raise ValueError('artifact run identity mismatch')
    if not re.fullmatch(r'bv-\d+|bcensus',name):raise ValueError('unsupported batch artifact')
    limit=40*1024*1024 if name=='bcensus' else 16*1024*1024
    if len(raw)>limit:raise ValueError('archive exceeds compressed byte cap')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        def member(n,required=False):
            entries=[x for x in z.infolist() if x.filename==n]
            if not entries and not required:return b''
            if len(entries)!=1 or entries[0].file_size>64*1024*1024:raise ValueError('missing, duplicate or oversized member: '+n)
            return z.read(entries[0])
        lines=member('verdicts.jsonl',True).decode('utf-8').splitlines()
        done_rows=parse_done_tsv(member('done.tsv').decode('utf-8'))
    parsed=[parse_batch_line(line) for line in lines if line.strip()]
    source=f'https://github.com/{REPO}/actions/runs/{rid}/artifacts/{aid}'
    before=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
    with db:
        for pr,head,ts,path in done_rows:
            insert(db,'path_evidence',ts,{'pr':pr,'head':head,'path':path},source,['batch-done',pr,head,path])
        for p,ts in parsed:
            if since and epoch(ts)<epoch(since) or until and epoch(ts)>=epoch(until):continue
            insert(db,'check',ts,p,source,['batch',p['pr'],p['head'],ts,p['verdict'],p.get('merge')])
        meta={'run':rid,'artifact':aid,'name':name,'record_count':len(parsed),'first_verdict':min((ts for _,ts in parsed),default=None),'last_verdict':max((ts for _,ts in parsed),default=None),'sha256':hashlib.sha256(raw).hexdigest(),'compressed_bytes':len(raw),'proof_path_marks':len(done_rows),'selection_since':since,'selection_until':until}
        insert(db,'batch_archive',artifact.get('created_at') or meta['last_verdict'] or now(),meta,source,[aid])
        import_key=f'artifact:{aid}' if not since and not until else f'artifact:{aid}:window:{since}:{until}'
        status(db,import_key,'ok',f'{len(parsed)} raw verdict rows; {len(done_rows)} proof-path marks; rolling records deduplicated')
    return {'rows':len(parsed),'new_events':db.execute('SELECT COUNT(*) FROM events').fetchone()[0]-before,'meta':meta}


def collect_batch(db,c,run):
    rid=run['id']; attempt=run.get('run_attempt',1); key=f'batch:{rid}:{attempt}'
    if done(db,key): return
    if not trusted_batch_run(run):
        status(db,key,'unsupported','not a verified upstream main batch workflow');db.commit();return
    artifacts=list(c.pages(BASE+f'/actions/runs/{rid}/artifacts',{},'artifacts')); candidates=[a for a in artifacts if re.fullmatch(r'bv-\d+|bcensus',a.get('name',''))]
    bad=0; imported=0
    for a in candidates:
        aid=a['id']; k=f'artifact:{aid}'
        if done(db,k): imported+=1;continue
        if a.get('expired'): status(db,k,'expired','artifact expired');bad+=1;continue
        limit=40*1024*1024 if a['name']=='bcensus' else 16*1024*1024
        if a.get('size_in_bytes',0)>limit:status(db,k,'oversize','artifact exceeds cap');bad+=1;continue
        try:
            raw=c.get(BASE+f'/actions/artifacts/{aid}/zip',binary=True,limit=limit)
            import_batch_zip(db,raw,run,a);imported+=1
        except Budget: raise
        except Exception as exc: status(db,k,'error',exc);db.commit();bad+=1
    status(db,key,'partial' if bad or not candidates else 'ok',f'{imported} imported artifact(s), {bad} unavailable; shard completeness not established');db.commit()

def collect_ci(db,c,run):
    rid=run['id']; attempt=run.get('run_attempt',1); key=f'ci:{rid}:{attempt}'
    if done(db,key):return
    jobs=list(c.pages(BASE+f'/actions/runs/{rid}/attempts/{attempt}/jobs',{},'jobs'))
    for j in jobs:
        start=j.get('started_at'); end=j.get('completed_at')
        if j.get('conclusion')=='skipped' or not start or not end:continue
        seconds=epoch(end)-epoch(start)
        if seconds<0:continue
        payload={'run':rid,'job':j['id'],'name':j.get('name'),'conclusion':j.get('conclusion'),'started_at':start,'completed_at':end,'duration_s':seconds,'duration_basis':'api_job_span'}
        insert(db,'ci_job',end,payload,f"https://github.com/{REPO}/actions/runs/{rid}/job/{j['id']}",[j['id'],attempt])
    status(db,key,'ok',f'{len(jobs)} job metadata records visited');db.commit()

def collect(db,since,until,max_requests,workflows):
    c=Client(max_requests); since=instant(since);until=instant(until)
    if epoch(since)>=epoch(until):raise ValueError('since must precede until')
    if epoch(until)-epoch(since)>7*86400:raise ValueError('use explicit windows of 7 days or less')
    for workflow in workflows:
        key=f'window:{workflow}:{since}:{until}'; n=0
        try:
            # Created-at windows are not completion-time coverage. Re-run overlapping windows to capture late runs.
            params={'created':since[:19]+'Z..'+until[:19]+'Z'}
            for run in c.pages(BASE+f'/actions/workflows/{workflow}.yml/runs',params,'workflow_runs'):
                if run.get('status')!='completed':continue
                if workflow=='check-proof':collect_individual(db,c,run)
                elif workflow=='batch-check':collect_batch(db,c,run)
                elif workflow=='test':collect_ci(db,c,run)
                n+=1
            status(db,key,'partial',f'{n} completed runs visited; no complete platform coverage claim')
        except Budget as exc:
            status(db,key,'partial',f'{n} runs visited; {exc}');db.commit();break
        except Exception as exc:
            status(db,key,'error',f'{n} runs visited; {exc}');db.commit();break
        db.commit()
    return c.calls

def import_git(db,repo_dir,ref,since,until,max_commits=10000):
    env={**os.environ,'GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0','GIT_OPTIONAL_LOCKS':'0','GIT_ALLOW_PROTOCOL':'file'}
    def git(*args):return subprocess.check_output(['git','-C',str(repo_dir),*args],env=env,stderr=subprocess.PIPE,timeout=60)
    tip=git('rev-parse','--verify',ref+'^{commit}').decode().strip()
    if not sha(tip):raise ValueError('invalid commit')
    rows=git('log','--first-parent','--format=%H%x09%P%x09%ct',f'--since={instant(since)}',f'--until={instant(until)}',f'--max-count={max_commits+1}',tip).decode().splitlines(); errors=0
    for row in rows[:max_commits]:
        commit,parents,ts=row.split('\t'); par=parents.split()
        if not par:errors+=1;continue
        try:
            raw=git('diff','--name-status','-z','--no-renames','--no-ext-diff',par[0],commit,'--','proofs/','reductions/','statements/').decode('utf-8').split('\0')
            if raw[-1]!='' or len(raw[:-1])%2:raise ValueError('unexpected diff schema')
            for st,path in zip(raw[0:-1:2],raw[1:-1:2]):
                if st not in ('A','M') or kind(path)=='unknown':continue
                p={'commit':commit,'path':path,'change':st,'pr':None,'head':None,'timestamp_basis':'git_committer_time_proxy'}
                insert(db,'publication',int(ts),p,f'https://github.com/{REPO}/commit/{commit}',[commit,path,'git'])
        except (subprocess.SubprocessError,ValueError,UnicodeError):errors+=1
    status(db,f'git:{tip}:{since}:{until}','partial',f'{min(len(rows),max_commits)} first-parent commits scanned; {errors} failures; truncated={len(rows)>max_commits}; timestamp proxy; local history may be shallow');db.commit()
    return min(len(rows),max_commits)
