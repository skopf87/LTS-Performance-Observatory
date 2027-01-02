"""One explicit, bounded REST capture for Phase 15 calibration. Never scheduled.

Uses the existing upstream-only GET client and audit gate. Stops on the first
HTTP 403/429 (Client sets its budget to zero) and never retries. Raw responses go
to a private output folder; only minimized extracts are later committed.
"""
import base64, gzip, json, pathlib, re, sys, urllib.parse
from .collector import BASE, Budget, Client
from .collector_guard import audit

RUN = 53157679363
SOURCES = ('tools/batch_lib.sh', 'tools/batch_pr.sh', 'tools/git_merge.sh', 'tools/rest_merge.py')


def attempt(log, name, call):
    try:
        value = call()
        log.append([name, 'ok'])
        return value
    except Budget as e:
        log.append([name, 'stopped: ' + str(e)])
        raise
    except Exception as e:
        log.append([name, type(e).__name__ + ': ' + str(e)[:200]])


def discover(out):
    """Run metadata, neighbouring runs and the pinned tool sources: <= 12 requests."""
    c = Client(12)
    log = []
    try:
        run = attempt(log, 'run', lambda: c.get(BASE + f'/actions/runs/{RUN}'))
        keep = ('id', 'name', 'path', 'event', 'head_branch', 'head_sha', 'run_attempt', 'status', 'conclusion', 'created_at', 'run_started_at', 'updated_at', 'workflow_id')
        (out / 'run.json').write_text(json.dumps({k: run.get(k) for k in keep}, indent=1))
        rows = attempt(log, 'neighbours', lambda: c.get(BASE + f"/actions/workflows/{run['workflow_id']}/runs", {'per_page': 100}))
        if rows:
            (out / 'neighbours.json').write_text(json.dumps([{k: r.get(k) for k in keep} for r in rows['workflow_runs']], indent=1))
        sha = run['head_sha']
        for path in (*SOURCES, run['path'].split('@')[0]):
            def source():
                meta = c.get(BASE + '/contents/' + path, {'ref': sha})
                if not meta.get('content'):
                    meta = c.get(BASE + '/git/blobs/' + meta['sha'])
                return base64.b64decode(meta['content'])
            raw = attempt(log, path, source)
            if raw:
                (out / pathlib.Path(path).name).write_bytes(raw)
    except Budget:
        pass
    (out / 'requests.json').write_text(json.dumps({'calls': c.calls, 'log': log, 'cooldown_until': c.cooldown_until}, indent=1))


# Landing-related log templates of the pinned tools/batch_pr.sh and batch_lib.sh.
KEEP = re.compile(
    r"group push|push gap|merger's turn|main moved|group of \d|landed in one push|REST|could not be read|"
    r"refused|lost|next group|planned again|left open|pass ended|claim|site lane|receipt|time limit|"
    r"BATCH_(SHARDS|GROUP|PUSH|LAND|MERGER|LOOP)|cancel|timed out|no space", re.I)
SUBJECT = re.compile(r'^\[(batch|site)\] (\d+) (?:files?|receipts?|proofs?)\b')


class Paged(Client):
    """Adds cursor pagination for the activity listing; same budget, scope and refusal rules."""

    def __init__(self, n):
        super().__init__(n)
        self.link = ''
        opener = self.opener
        outer = self

        class Recording:
            def open(self, *a, **k):
                r = opener.open(*a, **k)
                outer.link = r.headers.get('Link', '') or ''
                return r
        self.opener = Recording()

    def cursor(self):
        m = re.search(r'<([^>]+)>;\s*rel="next"', self.link)
        return urllib.parse.parse_qs(urllib.parse.urlsplit(m[1]).query).get('after', [None])[0] if m else None


def jobs_of(c, rid):
    rows = c.get(BASE + f'/actions/runs/{rid}/jobs', {'per_page': 100})['jobs']
    return [{k: j.get(k) for k in ('id', 'name', 'status', 'conclusion', 'started_at', 'completed_at')} for j in rows]


def evidence(out):
    """Landing logs of the reference run and one later loop run, pushes and commit classes: <= 80 requests.

    Holdout rule, fixed before any log was read: the first completed loop run (at least 10 jobs
    that ran for an hour) created after the reference run.
    """
    c = Paged(80)
    log = []
    try:
        wf = attempt(log, 'run', lambda: c.get(BASE + f'/actions/runs/{RUN}'))
        rows = c.get(BASE + f"/actions/workflows/{wf['workflow_id']}/runs", {'per_page': 100})['workflow_runs']
        rows = sorted((r for r in rows if r['created_at'] >= '2027-01-01T11:40:00Z'), key=lambda r: r['created_at'])
        jobs, holdout = {RUN: jobs_of(c, RUN)}, None
        for r in rows:
            if r['id'] == RUN or len(jobs) >= 17:
                continue
            if r['created_at'] > wf['updated_at'] and holdout:
                break
            js = jobs[r['id']] = jobs_of(c, r['id'])
            ran = [j for j in js if j['started_at'] and j['completed_at'] and j['completed_at'] > j['started_at'][:11] and j['conclusion'] in ('success', 'failure', 'cancelled')]
            if not holdout and r['created_at'] > wf['created_at'] and r['status'] == 'completed' and len(ran) >= 10:
                holdout = r['id']
        (out / 'jobs.json').write_text(json.dumps({'reference': RUN, 'holdout': holdout, 'jobs': jobs,
            'runs': [{k: r.get(k) for k in ('id', 'event', 'display_title', 'status', 'conclusion', 'created_at', 'updated_at')} for r in rows]}))
        print('holdout', holdout, 'calls', c.calls, flush=True)
        # Newest first; stops once older than the reference run.
        pushes, after = [], None
        for _ in range(12):
            q = {'ref': 'refs/heads/main', 'per_page': 100, 'time_period': 'day'}
            if after:
                q['after'] = after
            page = c.get(BASE + '/activity', q)
            pushes += [[a['timestamp'], a['activity_type'], a['before'], a['after'], (a.get('actor') or {}).get('login', '')] for a in page]
            after = c.cursor()
            if not page or not after or page[-1]['timestamp'] < wf['created_at']:
                break
        (out / 'activity.json').write_text(json.dumps(pushes))
        print('pushes', len(pushes), 'calls', c.calls, flush=True)
        for rid in (RUN, holdout):
            for j in jobs.get(rid) or []:
                if not j['started_at'] or j['conclusion'] == 'skipped':
                    continue
                raw = attempt(log, f"log {rid} {j['name']}", lambda: c.get(BASE + f"/actions/jobs/{j['id']}/logs", binary=True, limit=64 * 1024 * 1024))
                if raw is None:
                    continue
                (out / 'raw').mkdir(exist_ok=True)
                with gzip.open(out / 'raw' / f"{rid}-{j['id']}.log.gz", 'wb') as f:
                    f.write(raw)
                lines = raw.decode('utf-8-sig', 'replace').splitlines()
                (out / f"lines-{rid}-{j['id']}.txt").write_text('\n'.join(l[:320] for l in lines if KEEP.search(l)))
        # Commit classes around both runs, newest first, with whatever budget is left.
        for rid in (RUN, holdout):
            js = [j for j in jobs.get(rid) or [] if j['started_at'] and j['completed_at']]
            if not js:
                continue
            since, until, rowsc = min(j['started_at'] for j in js), max(j['completed_at'] for j in js), []
            for page in range(1, 13):
                if c.remaining < 2:
                    break
                got = c.get(BASE + '/commits', {'sha': 'main', 'since': since, 'until': until, 'per_page': 100, 'page': page})
                for g in got:
                    subject = g['commit']['message'].split('\n')[0]
                    m = SUBJECT.match(subject)
                    kind = m[1] if m else 'numbered' if re.search(r'\(#\d+\)$', subject) else 'other'
                    rowsc.append([g['sha'], g['commit']['committer']['date'], [p['sha'] for p in g['parents']], kind, int(m[2]) if m else None])
                if len(got) < 100:
                    break
            (out / f'commits-{rid}.json').write_text(json.dumps({'since': since, 'until': until, 'rows': rowsc}))
    except Budget as e:
        log.append(['budget', str(e)])
    finally:
        (out / 'requests.json').write_text(json.dumps({'calls': c.calls, 'log': log, 'cooldown_until': c.cooldown_until}, indent=1))


def statement(out):
    """The maintainer's own words on withdrawn PR 432784, to read his rates as he defined them: 3 requests."""
    c = Client(3)
    log, got = [], {}
    try:
        for name, path in (('pull', '/pulls/432784'), ('comments', '/issues/432784/comments'), ('reviews', '/pulls/432784/reviews')):
            r = attempt(log, name, lambda: c.get(BASE + path, None if name == 'pull' else {'per_page': 100}))
            rows = [r] if name == 'pull' else r or []
            got[name] = [{'at': x.get('created_at') or x.get('submitted_at'), 'role': x.get('author_association'), 'url': x.get('html_url'), 'body': x.get('body')} for x in rows if x]
    except Budget:
        pass
    (out / 'statement.json').write_text(json.dumps(got))
    (out / 'requests.json').write_text(json.dumps({'calls': c.calls, 'log': log, 'cooldown_until': c.cooldown_until}, indent=1))


if __name__ == '__main__':
    sys.addaudithook(audit)
    folder = pathlib.Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    {'discover': discover, 'evidence': evidence, 'statement': statement}[sys.argv[1]](folder)
