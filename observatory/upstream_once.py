"""One explicit, bounded REST capture for Phase 15 calibration. Never scheduled.

Uses the existing upstream-only GET client and audit gate. Stops on the first
HTTP 403/429 (Client sets its budget to zero) and never retries. Raw responses go
to a private output folder; only minimized extracts are later committed.
"""
import base64, json, pathlib, sys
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


if __name__ == '__main__':
    sys.addaudithook(audit)
    folder = pathlib.Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    {'discover': discover}[sys.argv[1]](folder)
