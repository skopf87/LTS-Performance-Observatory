"""Phase 15.7: single publisher recovery under real SIGKILL, loopback Git only.

Publisher and checkers are separate OS processes with their own clones and one
SQLite queue. The audit reads the bare remote and the checkers' append-only log,
never the publisher's opinion of itself. Synthetic checks, no Lean.
"""

import argparse
import csv
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from observatory.landing_lab import Backend, Lab, require, run
from observatory.publisher_store import Corrupt, Fenced, Store

ROOT = Path(__file__).resolve().parents[1]
TTL = 0.5  # publisher lease seconds
GROUP = 3  # batches per publication attempt
EXIT_CORRUPT, EXIT_FENCED, EXIT_STUCK = 3, 4, 5
# Deliberately unsafe publishers, used only to prove the audit notices.
BROKEN = ("equality", "blind", "no_adopt", "skip_dep", "trust_push", "keep_locks")
KILL_FIELDS = (
    "iteration", "kill", "target", "delay_ms", "last_phase", "main_commits_at_kill",
)


# ---------------------------------------------------------------- child processes


def append(path, **record):
    """One write() per line with O_APPEND, so concurrent writers do not interleave."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(record) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def lines(path):
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines()]


def die():
    os.kill(os.getpid(), signal.SIGKILL)


def git(clone, *args, body=""):
    return run(args, clone, body.encode()).stdout.decode().strip()


def prepare_clone(clone, clear_locks=True):
    """A clone belongs to one identity, so its leftover locks are from a dead run."""
    clone.mkdir(exist_ok=True)
    if clear_locks:
        for lock in clone.rglob("*.lock"):
            lock.unlink(missing_ok=True)
    git(clone, "init", "-q", "--bare", "-b", "main", ".")


def fetch(clone, url):
    p = run(
        ["-c", "http.followRedirects=false", "fetch", "-q", "--no-tags", url,
         "+refs/heads/main:refs/lab/live", "+refs/pr/*:refs/pr/*"],
        clone,
        check=False,
    )
    return git(clone, "rev-parse", "refs/lab/live") if p.returncode == 0 else None


def tree(clone, commit):
    return {
        s.split("\t")[1]: s.split()[2]
        for s in git(clone, "ls-tree", commit).splitlines()
    }


def contains(clone, commit, main):
    """Ancestry, never equality. A commit this clone never saw is not on main."""
    p = run(["merge-base", "--is-ancestor", commit, main], clone, check=False)
    if p.returncode in (0, 1):
        return p.returncode == 0
    probe = run(["cat-file", "-e", commit + "^{commit}"], clone, check=False)
    require(probe.returncode != 0, ("ancestry probe failed", p.stderr))
    return False


def check(clone, log, pr, head, dep_blob):
    """Synthetic checker: payload names this batch and a nonnegative dep version."""
    data = git(clone, "cat-file", "blob", dep_blob).split(":")
    require(data[0] == str(pr) and int(data[1]) >= 0, data)
    require(git(clone, "show", f"{head}:proof{pr}") == f"checked {pr}", pr)
    append(log, pr=pr, head=head, dep=dep_blob, at=time.time())


def checker(a):
    prepare_clone(a.clone)
    deadline = time.monotonic() + a.deadline
    while (live := fetch(a.clone, a.url)) is None:
        require(time.monotonic() < deadline, "checker could not fetch main")
        time.sleep(0.02)
    files = tree(a.clone, live)
    dep = files[f"dep{a.pr}"]
    proof = git(a.clone, "rev-parse", f"{a.head}:proof{a.pr}")
    check(a.clone, a.checks, a.pr, a.head, dep)
    if a.crash == "before_submit":
        die()
    store = Store(a.db)
    new = store.submit(
        a.pr, a.head, f"proof{a.pr}", proof, f"dep{a.pr}", dep,
        f"checker-{os.getpid()}", time.time(),
        before_commit=die if a.crash == "in_submit" else None,
    )
    if a.crash == "before_ack":
        die()
    append(a.events, who="checker", ev="ack", pr=a.pr, new=new)
    return 0


def publisher(a):
    try:
        store = Store(a.db)
    except Corrupt as error:
        append(a.events, who=a.name, ev="corrupt", detail=str(error))
        return EXIT_CORRUPT
    deadline = time.monotonic() + a.deadline
    fired = set()

    def note(ev, **more):
        append(a.events, who=a.name, ev=ev, **more)

    def point(name):
        if name in fired:
            return
        fired.add(name)
        if a.crash == name:
            note("crash", point=name)
            die()
        if a.pause == name:
            note("pause", point=name)
            os.kill(os.getpid(), signal.SIGSTOP)

    note("start")
    owner = f"{a.name}:{os.getpid()}"
    while (epoch := store.acquire(owner, time.time(), TTL)) is None:
        if store.counts()["published"] >= a.expect:
            return 0
        if time.monotonic() > deadline:
            return EXIT_STUCK
        time.sleep(0.02)
    note("lease", epoch=epoch)
    try:
        prepare_clone(a.clone, clear_locks=a.broken != "keep_locks")
        while time.monotonic() < deadline:
            store.renew(epoch, time.time(), TTL)
            counts = store.counts()
            if counts["published"] >= a.expect and not store.unresolved(epoch):
                return 0
            if not counts["ready"] + counts["attempted"] + counts["recheck"]:
                time.sleep(0.01)
                continue
            note("fetch")
            live = fetch(a.clone, a.url)
            if live is None:
                note("fetch_failed")
                time.sleep(0.03)
                continue
            # 1. Settle every earlier intent against the fetched main.
            for attempt in store.unresolved(epoch):
                if a.broken == "blind":
                    landed = False
                elif a.broken == "equality":
                    landed = attempt["tip"] == live
                else:
                    landed = contains(a.clone, attempt["tip"], live)
                store.resolve(epoch, attempt["id"], landed, time.time())
                note("recovered", attempt=attempt["id"], landed=landed)
            # 2. A push whose sender died may be applied AFTER we judged it absent.
            #    Any such head on the base we are about to build on is published.
            if a.broken not in ("equality", "blind", "no_adopt"):
                for row in store.batches("ready") + store.batches("recheck"):
                    if contains(a.clone, row["head"], live):
                        store.adopt(epoch, row["id"], live, time.time())
                        note("adopted", pr=row["pr"])
            # 3. Dependency identity must match the base we are about to build on.
            files = tree(a.clone, live)
            if a.broken != "skip_dep":
                for row in store.batches("ready"):
                    if files[row["dep_path"]] != row["dep_blob"]:
                        store.mark_recheck(epoch, row["id"])
                        point("after_mark_recheck")
            for row in store.batches("recheck"):
                dep = files[row["dep_path"]]
                note("recheck", pr=row["pr"])
                check(a.clone, a.checks, row["pr"], row["head"], dep)
                store.complete_recheck(epoch, row["id"], dep, time.time())
            # 4. Plan, record, push.
            rows = store.ready(GROUP, time.time())
            if not rows:
                continue
            tip = live
            stamp = f"{int(time.time())} +0000"
            for row in rows:
                files[row["proof_path"]] = row["proof_blob"]
                root = git(
                    a.clone, "mktree",
                    body="".join(f"100644 blob {v}\t{k}\n" for k, v in files.items()),
                )
                tip = run(
                    ["commit-tree", root, "-p", tip, "-p", row["head"], "-m",
                     f"publish {row['pr']} epoch {epoch}"],
                    a.clone, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp,
                ).stdout.decode().strip()
            point("before_record")
            attempt = store.begin_attempt(
                epoch, live, tip, [r["id"] for r in rows], time.time()
            )
            note("recorded", attempt=attempt)
            point("after_record")
            note("push", attempt=attempt)
            sent = run(
                ["-c", "http.followRedirects=false", "push", "-q", a.url,
                 tip + ":refs/heads/main"],
                a.clone, check=False,
            )
            note("push_result", attempt=attempt, code=sent.returncode)
            if sent.returncode == 0 or a.broken == "trust_push":
                point("after_push")
                store.resolve(epoch, attempt, True, time.time())
                note("stored", attempt=attempt)
                point("after_store")
            else:
                store.mark_unknown(epoch, attempt)
                time.sleep(0.02)
        return EXIT_STUCK
    except Fenced as error:
        note("fenced", detail=str(error))
        return EXIT_FENCED


def child(argv):
    p = argparse.ArgumentParser()
    p.add_argument("role", choices=("_publisher", "_checker"))
    for name in ("db", "clone", "checks", "events"):
        p.add_argument(f"--{name}", type=Path, required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--crash")
    p.add_argument("--pause")
    p.add_argument("--broken", choices=BROKEN)
    p.add_argument("--name", default="A")
    p.add_argument("--expect", type=int, default=0)
    p.add_argument("--deadline", type=float, default=30.0)
    p.add_argument("--pr", type=int)
    p.add_argument("--head")
    a = p.parse_args(argv)
    return publisher(a) if a.role == "_publisher" else checker(a)


# ------------------------------------------------------------------ fault server


class Fault:
    """What the server does with one matching request."""

    def __init__(self, refuse=False, before=None, after=None, drop=False):
        self.refuse, self.before, self.after, self.drop = refuse, before, after, drop


class FaultBackend(Backend):
    def serve(self):
        url = urlsplit(self.path)
        kind = None
        if self.command == "GET" and "git-upload-pack" in url.query:
            kind = "fetch"
        elif self.command == "POST" and url.path.endswith("/git-receive-pack"):
            kind = "push"
        case = self.server.case
        # Checkers are never faulted: every scripted fault aims at the publisher.
        fault = case.fault(kind) if kind and case.faulting else None
        lab = self.server.lab
        if url.path not in (
            "/r.git/info/refs", "/r.git/git-upload-pack", "/r.git/git-receive-pack",
        ):
            self.send_error(404)
            return
        if fault and fault.refuse:
            self.send_error(429, "Too Many Requests")
            return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if fault and fault.before and fault.before() is False:
            self.close_connection = True  # request discarded, never applied
            return
        response = run(
            ["http-backend"], lab.root, body,
            GIT_PROJECT_ROOT=str(lab.root), GIT_HTTP_EXPORT_ALL="1",
            PATH_INFO=url.path, QUERY_STRING=url.query, REQUEST_METHOD=self.command,
            CONTENT_TYPE=self.headers.get("Content-Type", ""),
            CONTENT_LENGTH=str(len(body)), REMOTE_ADDR="127.0.0.1",
            SERVER_PROTOCOL="HTTP/1.0",
        )
        if fault and fault.after:
            fault.after()
        if fault and fault.drop:
            self.close_connection = True
            return
        headers, payload = response.stdout.split(b"\r\n\r\n", 1)
        self.send_response(200)
        for line in headers.decode().splitlines():
            k, v = line.split(":", 1)
            self.send_header(k, v.strip())
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = serve


class Server(ThreadingHTTPServer):
    daemon_threads = False  # server_close() waits for in-flight backends

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, address)


# ------------------------------------------------------------------ orchestration


class Case:
    def __init__(self, root, size, port, broken=None):
        self.root, self.size, self.broken = root, size, broken
        self.lab = Lab(root, size, port)
        for i, head in enumerate(self.lab.heads):
            self.lab.git("push", "-q", str(self.lab.remote), f"{head}:refs/pr/{i}")
        self.db, self.checks, self.events = (
            root / "queue.db", root / "checks.jsonl", root / "events.jsonl",
        )
        Store(self.db, create=True).close()
        self.fault = lambda kind: None
        self.faulting = False
        self.external_commits = []
        self.lock = threading.Lock()
        self.procs = []
        self.releases = []
        self.kills = self.version = 0
        self.deadline = 30.0  # publisher gives up (exit 5) after this many seconds

    def external(self, dep=None):
        """Another writer lands on main; optionally changes dependency `dep`."""
        with self.lock:
            lab = self.lab
            for _ in range(20):
                lab.git("fetch", "-q", str(lab.remote), "+refs/heads/main:refs/ext/main")
                live = lab.git("rev-parse", "refs/ext/main")
                files = lab.files(live)
                self.version += 1
                if dep is None:
                    files[f"external{self.version}"] = lab.blob(f"{self.version}")
                else:
                    files[f"dep{dep}"] = lab.blob(f"{dep}:{self.version}")
                commit = lab.commit(files, f"external {self.version}", live)
                sent = run(
                    ["push", "-q", str(lab.remote), commit + ":refs/heads/main"],
                    lab.client, check=False,
                )
                if sent.returncode == 0:
                    self.external_commits.append(commit)
                    return commit
            raise RuntimeError("external writer starved")

    def spawn(self, role, clone, *extra):
        argv = [
            sys.executable, "-m", "observatory.publisher_recovery", role,
            "--db", str(self.db), "--clone", str(self.root / clone),
            "--checks", str(self.checks), "--events", str(self.events),
            "--url", self.lab.url, *extra,
        ]
        with (self.root / "stderr.log").open("ab") as err:
            p = subprocess.Popen(argv, cwd=ROOT, stderr=err, start_new_session=True)
        self.procs.append(p)
        return p

    def start_checker(self, pr, crash=None):
        extra = ["--pr", str(pr), "--head", self.lab.heads[pr]]
        if crash:
            extra += ["--crash", crash]
        return self.spawn("_checker", f"check{pr}", *extra)

    def submit(self, prs=None):
        procs = [self.start_checker(i) for i in (prs or range(self.size))]
        for p in procs:
            self.wait(p, 0)

    def publisher(self, name="A", crash=None, pause=None):
        self.faulting = True
        extra = ["--name", name, "--expect", str(self.size),
                 "--deadline", str(self.deadline)]
        for flag, value in (("--crash", crash), ("--pause", pause), ("--broken", self.broken)):
            if value:
                extra += [flag, value]
        return self.spawn("_publisher", f"pub{name}", *extra)

    def wait(self, p, *codes):
        code = p.wait(timeout=45)
        if codes:
            log = self.root / "stderr.log"
            require(code in codes, (p.args[3], code, log.read_text()[-2000:]))
        if code == -signal.SIGKILL:
            self.kills += 1
        return code

    def kill(self, p):
        """SIGKILL our own child and its whole session (its git helpers too)."""
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
        return self.wait(p)

    def stopped(self, p):
        end = time.monotonic() + 30
        while time.monotonic() < end:
            require(p.poll() is None, ("exited before pausing", p.returncode))
            if Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "T":
                return
            time.sleep(0.01)
        raise RuntimeError("publisher never paused")

    def resume(self, p):
        os.killpg(p.pid, signal.SIGCONT)

    def drain(self, name="A", **kw):
        """Start a publisher and return the wall ms until it reports the queue drained."""
        start = time.perf_counter()
        code = self.wait(self.publisher(name, **kw))
        require(code in (0, EXIT_STUCK), ("publisher exit", code,
                (self.root / "stderr.log").read_text()[-2000:]))
        return round(1000 * (time.perf_counter() - start), 1)

    def cleanup(self):
        for release in self.releases:
            release.set()
        for p in self.procs:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()

    def audit(self):
        """Judge the bare remote against the checkers' log and the queue."""
        lab = self.lab

        def remote(*args):
            return run(args, lab.remote).stdout.decode().strip()

        store = Store(self.db)
        rows = [dict(r) for r in store.batches()]
        store.close()
        accepted = {r["head"]: r for r in rows}
        last_check = {c["pr"]: c["dep"] for c in lines(self.checks)}
        violations, seen, stale = [], {}, 0
        chain = remote("rev-list", "--first-parent", "--reverse", "--parents", "main")
        commits = [x.split() for x in chain.splitlines()]
        externals = set(self.external_commits)
        for oid, *parents in commits:
            if len(parents) < 2:
                if parents and oid not in externals:
                    violations.append(f"unexplained commit {oid[:8]}")
                continue
            head = parents[1]
            if head not in accepted:
                violations.append(f"unaccepted head {head[:8]}")
                continue
            seen[head] = seen.get(head, 0) + 1
            row = accepted[head]
            files = lab.files(oid, lab.remote)
            if files.get(row["dep_path"]) != last_check.get(row["pr"]):
                stale += 1
                violations.append(f"stale publication of batch {row['pr']}")
            if files.get(row["proof_path"]) != row["proof_blob"]:
                violations.append(f"wrong proof for batch {row['pr']}")
        duplicates = sum(n - 1 for n in seen.values())
        lost = len(accepted) - len(seen)
        if duplicates:
            violations.append(f"{duplicates} duplicate publications")
        if lost:
            violations.append(f"{lost} accepted batches not on main")
        missing = externals - {c[0] for c in commits}
        if missing:
            violations.append(f"{len(missing)} external commits lost")
        final = lab.files("main", lab.remote)
        for head, row in accepted.items():
            if (row["state"] == "published") != (head in seen):
                violations.append(f"queue/remote disagree on batch {row['pr']}")
            if head in seen and final.get(row["proof_path"]) != row["proof_blob"]:
                violations.append(f"proof {row['pr']} not preserved")
        events = lines(self.events)
        acked = {e["pr"] for e in events if e["ev"] == "ack"}
        if acked - {r["pr"] for r in rows}:
            violations.append("acknowledged work missing from queue")

        def count(ev):
            return sum(e["ev"] == ev for e in events)

        return dict(
            accepted=len(accepted), published=len(seen), lost=lost,
            duplicates=duplicates, stale_publications=stale,
            rechecks=count("recheck"), fetches=count("fetch"), pushes=count("push"),
            kills=self.kills, violations=violations,
        )


@contextmanager
def case(size=6, broken=None):
    with (
        tempfile.TemporaryDirectory() as d,
        Server(("127.0.0.1", 0), FaultBackend) as server,
    ):
        c = Case(Path(d), size, server.server_port, broken)
        server.lab, server.case = c.lab, c
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield c
        finally:
            c.cleanup()
            server.shutdown()
            thread.join()


# ---------------------------------------------------------------------- scenarios


def script(**faults):
    """Apply the listed Faults to successive fetch/push requests, then none."""
    queues = {k: list(v) for k, v in faults.items()}
    lock = threading.Lock()

    def fault(kind):
        with lock:
            return queues[kind].pop(0) if queues.get(kind) else None

    return fault


def normal(c):
    c.submit()
    c.drain()
    return {}


def competing_pushes(c):
    c.submit()
    c.fault = script(push=[Fault(before=c.external), Fault(before=c.external)])
    c.drain()
    return {}


def dependency_change(c):
    c.submit()
    c.external(dep=1)
    c.external(dep=4)
    c.drain()
    got = sorted(e["pr"] for e in lines(c.events) if e["ev"] == "recheck")
    return {"rechecked": got, "expect_rechecks": [1, 4]}


def dependency_change_in_flight(c):
    """The dependency moves while the push is on the wire; CAS forces a recheck."""
    c.submit()
    c.fault = script(push=[Fault(before=lambda: c.external(dep=2))])
    c.drain()
    got = sorted(e["pr"] for e in lines(c.events) if e["ev"] == "recheck")
    return {"rechecked": got, "expect_rechecks": [2]}


def fetch_429(c):
    c.submit()
    c.fault = script(fetch=[Fault(refuse=True)] * 3)
    c.drain()
    return {}


def push_429(c):
    c.submit()
    c.fault = script(push=[Fault(refuse=True)] * 2)
    c.drain()
    return {}


def lost_ack(c):
    c.submit()
    c.fault = script(push=[Fault(after=c.external, drop=True)])
    c.drain()
    return {}


def kill_at(point, prepare=None):
    def scenario(c):
        c.submit()
        if prepare:
            prepare(c)
        c.wait(c.publisher(crash=point), -signal.SIGKILL)
        return {"crash_point": point, "recovery_ms": c.drain()}

    return scenario


def kill_in_flight(outcome):
    """Kill publisher and git while the server holds the push request."""

    def scenario(c):
        c.submit()
        arrived, release, applied = (threading.Event() for _ in range(3))
        c.releases.append(release)

        def hold():
            arrived.set()
            release.wait(30)
            return outcome != "not_applied"

        c.fault = script(push=[Fault(before=hold, after=applied.set)])
        a = c.publisher()
        require(arrived.wait(30), "push never arrived")
        c.kill(a)
        if outcome == "applied_late":
            # New publisher judges the push absent and records a fresh attempt ...
            start = time.perf_counter()
            b = c.publisher(pause="after_record")
            c.stopped(b)
            # ... then the dead publisher's request is applied underneath it.
            release.set()
            require(applied.wait(30), "held push never applied")
            c.resume(b)
            c.wait(b, 0, EXIT_STUCK)
            ms = round(1000 * (time.perf_counter() - start), 1)
        else:
            release.set()
            if outcome == "applied":
                require(applied.wait(30), "held push never applied")
            ms = c.drain()
        return {"crash_point": f"push_in_flight_{outcome}", "recovery_ms": ms}

    return scenario


def checker_kill(point):
    def scenario(c):
        c.wait(c.start_checker(0, crash=point), -signal.SIGKILL)
        store = Store(c.db)
        durable = len(store.batches())
        store.close()
        c.submit()  # unacknowledged work is checked again; idempotent if it landed
        c.drain()
        return {
            "crash_point": f"checker_{point}", "rows_after_kill": durable,
            "expect_rows_after_kill": int(point == "before_ack"),
        }

    return scenario


def concurrent_publishers(c):
    c.submit()
    a, b = c.publisher("A"), c.publisher("B")
    c.wait(a, 0, EXIT_FENCED)
    c.wait(b, 0, EXIT_FENCED)
    return {}


def paused_publisher(resume_first):
    """A is stopped between recording and pushing; B takes over after the lease."""

    def scenario(c):
        c.submit()
        a = c.publisher("A", pause="after_record")
        c.stopped(a)
        start = time.perf_counter()
        if resume_first:
            b = c.publisher("B", pause="after_record")
            c.stopped(b)
            c.resume(a)
            code = c.wait(a)
            c.resume(b)
            c.wait(b, 0, EXIT_STUCK)
            ms = round(1000 * (time.perf_counter() - start), 1)
        else:
            ms = c.drain("B")
            c.resume(a)
            code = c.wait(a)
        return {
            "crash_point": "paused_after_record", "recovery_ms": ms,
            "old_publisher_exit": code, "expect_old_publisher_exit": EXIT_FENCED,
        }

    return scenario


def backlog_restart(c):
    c.submit(range(5))
    c.wait(c.publisher(crash="after_store"), -signal.SIGKILL)
    c.submit(range(5, c.size))  # accepted while no publisher is running
    return {"crash_point": "after_store_with_backlog", "recovery_ms": c.drain()}


def stale_git_lock(c):
    c.submit()
    c.wait(c.publisher(crash="after_record"), -signal.SIGKILL)
    lock = c.root / "pubA" / "refs" / "lab" / "live.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("")  # what a git killed mid-fetch leaves behind
    return {"crash_point": "stale_ref_lock", "recovery_ms": c.drain()}


def damage(db, how):
    size = db.stat().st_size
    if how == "deleted":
        db.unlink()
    elif how == "empty":
        os.truncate(db, 0)
    elif how == "truncated":
        os.truncate(db, size // 2)
    else:
        with db.open("r+b") as f:
            f.seek(0 if how == "header" else 4096)
            f.write(b"\xa5" * (100 if how == "header" else 4096))


def corrupt_queue(how):
    def scenario(c):
        c.submit()
        for suffix in ("-wal", "-shm"):
            require(not Path(str(c.db) + suffix).exists(), "queue not checkpointed")
        before = c.lab.git("rev-parse", "main", repo=c.lab.remote)
        damage(c.db, how)
        code = c.wait(c.publisher())
        after = c.lab.git("rev-parse", "main", repo=c.lab.remote)
        violations = []
        if code != EXIT_CORRUPT or before != after:
            violations.append(f"did not fail closed: exit {code}")
        # The queue is unreadable by design, so there is nothing to reconcile.
        return {
            "crash_point": f"queue_{how}", "publisher_exit": code,
            "only": dict(
                accepted=c.size, published=0, lost=None, duplicates=0,
                stale_publications=0, rechecks=0, fetches=0,
                pushes=sum(e["ev"] == "push" for e in lines(c.events)),
                kills=0, violations=violations,
            ),
        }

    return scenario


SCENARIOS = {
    "normal": normal,
    "competing_pushes": competing_pushes,
    "dependency_change": dependency_change,
    "dependency_change_in_flight": dependency_change_in_flight,
    "fetch_429": fetch_429,
    "push_429": push_429,
    "lost_ack_then_external": lost_ack,
    "kill_before_record": kill_at("before_record"),
    "kill_after_record": kill_at("after_record"),
    "kill_during_recheck": kill_at("after_mark_recheck", lambda c: c.external(dep=3)),
    "kill_in_flight_applied": kill_in_flight("applied"),
    "kill_in_flight_not_applied": kill_in_flight("not_applied"),
    "kill_in_flight_applied_late": kill_in_flight("applied_late"),
    "kill_after_push": kill_at("after_push"),
    "kill_after_store": kill_at("after_store"),
    "stale_git_lock": stale_git_lock,
    "checker_kill_before_submit": checker_kill("before_submit"),
    "checker_kill_in_submit": checker_kill("in_submit"),
    "checker_kill_before_ack": checker_kill("before_ack"),
    "two_publishers": concurrent_publishers,
    "paused_publisher_resumes_late": paused_publisher(False),
    "paused_publisher_resumes_first": paused_publisher(True),
    "backlog_restart": backlog_restart,
    **{
        f"queue_{how}": corrupt_queue(how)
        for how in ("deleted", "empty", "truncated", "header", "page")
    },
}


def run_scenario(name, size=8, broken=None, deadline=30.0):
    start = time.perf_counter()
    with case(size, broken) as c:
        c.deadline = deadline
        extra = SCENARIOS[name](c)
        result = extra.pop("only", None) or c.audit()
    for key in [k for k in extra if k.startswith("expect_")]:
        actual = extra[{"expect_rechecks": "rechecked"}.get(key, key[7:])]
        if actual != extra[key]:
            result["violations"].append(f"{key[7:]}: wanted {extra[key]}, got {actual}")
        del extra[key]
    return dict(
        scenario=name, **result, crash_point=None, recovery_ms=None,
    ) | extra | {"wall_ms": round(1000 * (time.perf_counter() - start), 1)}


# --------------------------------------------------------------- random campaign


def iteration(i, seed=1, size=6):
    rng = random.Random(f"{seed}:{i}")
    faults = random.Random(f"{seed}:{i}:faults")
    kills = []
    with case(size) as c:

        def fault(kind):
            if kind != "push":
                return None
            before_s, after_s = faults.uniform(0, 0.08), faults.uniform(0, 0.08)
            roll, dep = faults.random(), faults.randrange(size)

            def before():
                time.sleep(before_s)
                if roll < 0.25:
                    c.external(dep=dep if roll < 0.10 else None)

            return Fault(before=before, after=lambda: time.sleep(after_s),
                         drop=roll > 0.85)

        c.fault = fault
        victim = rng.randrange(size) if rng.random() < 0.25 else None
        checkers = [c.start_checker(pr) for pr in range(size)]
        seen = 0  # events already written when the current publisher was spawned
        publisher = c.publisher()
        if victim is not None:
            delay = rng.uniform(0, 0.4)
            time.sleep(delay)
            if c.kill(checkers[victim]) == -signal.SIGKILL:
                kills.append(("checker", delay, ""))
                checkers[victim] = c.start_checker(victim)
        # The first kill is always attempted; each restart may be killed again.
        recovery_start = None
        for _ in range(5):
            delay = rng.uniform(0.05, 1.2)
            try:
                publisher.wait(timeout=delay)
                break
            except subprocess.TimeoutExpired:
                pass
            if c.kill(publisher) != -signal.SIGKILL:
                break
            mine = [e["ev"] for e in lines(c.events)[seen:] if e["who"] == "A"]
            main = int(c.lab.git("rev-list", "--count", "main", repo=c.lab.remote))
            kills.append(("publisher", delay, mine[-1] if mine else "booting", main - 1))
            recovery_start = time.perf_counter()
            seen = len(lines(c.events))
            publisher = c.publisher()
            if rng.random() > 0.6:
                break
        code = c.wait(publisher)
        recovery = (
            round(1000 * (time.perf_counter() - recovery_start), 1)
            if recovery_start else None
        )
        for p in checkers:
            c.wait(p, 0)
        # A publisher may only finish after every checker has been acknowledged.
        result = c.audit()
        if code != 0:
            result["violations"].append(f"publisher exit {code}")
    rows = [
        dict(zip(KILL_FIELDS, (i, n, k[0], round(1000 * k[1], 1), k[2],
                               k[3] if len(k) > 3 else "")))
        for n, k in enumerate(kills)
    ]
    return dict(iteration=i, recovery_ms=recovery, **result), rows


def campaign(n, seed=1, jobs=None):
    jobs = jobs or min(4, os.cpu_count() or 1)
    with ThreadPoolExecutor(jobs) as pool:
        done = list(pool.map(lambda i: iteration(i, seed), range(n)))
    results = [r for r, _ in done]
    kills = [k for _, rows in done for k in rows]
    keys = ("accepted", "published", "lost", "duplicates", "stale_publications",
            "rechecks", "fetches", "pushes", "kills")
    times = sorted(r["recovery_ms"] for r in results if r["recovery_ms"] is not None)
    phases = {}
    for k in kills:
        label = f"{k['target']}:{k['last_phase']}".rstrip(":")
        phases[label] = phases.get(label, 0) + 1
    return dict(
        iterations=n, seed=seed, jobs=jobs,
        **{k: sum(r[k] for r in results) for k in keys},
        iterations_with_kill=sum(r["kills"] > 0 for r in results),
        kills_by_phase=dict(sorted(phases.items())),
        recovery_ms=dict(
            samples=len(times),
            median=times[len(times) // 2] if times else None,
            p95=times[int(0.95 * (len(times) - 1))] if times else None,
            max=times[-1] if times else None,
        ),
        violations=[
            f"iteration {r['iteration']}: {v}" for r in results for v in r["violations"]
        ],
    ), kills


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] and argv[0] in ("_publisher", "_checker"):
        return child(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--random", type=int, default=100, metavar="N")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--jobs", type=int)
    a = parser.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    scenarios = []
    for name in SCENARIOS:
        row = run_scenario(name)
        scenarios.append(row)
        print(name, "FAIL" if row["violations"] else "ok", row["violations"] or "", flush=True)
    summary, kills = campaign(a.random, a.seed, a.jobs)
    print(json.dumps(summary, indent=2))
    (a.out / "scenarios.json").write_text(
        json.dumps(dict(scenarios=scenarios, random=summary), indent=2) + "\n"
    )
    with (a.out / "kills.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, KILL_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(kills)
    return int(bool(summary["violations"] or any(s["violations"] for s in scenarios)))


if __name__ == "__main__":
    sys.exit(main())
