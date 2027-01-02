"""Loopback-only Git landing experiment. No production remotes, credentials or sleeps."""

import argparse
import csv
import os
import random
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

# Per-discovery refusal %, competing push %, blackout seconds and scope.
# A concurrent writer always wins its scheduled slot before our normal push.
CASES = {
    "baseline": (0, 0, 0, 0, ""),
    "fetch10": (10, 0, 0, 0, ""),
    "fetch30": (30, 0, 0, 0, ""),
    "push10": (0, 10, 0, 0, ""),
    "push30": (0, 30, 0, 0, ""),
    **{
        f"{scope}{s}": (0, 0, 0, s, scope)
        for scope in ("all", "write")
        for s in (60, 180, 300)
    },
    "race10": (0, 0, 10, 0, ""),
    "race30": (0, 0, 30, 0, ""),
    "race70": (0, 0, 70, 0, ""),
    "dependency30": (0, 0, 30, 0, ""),
    "combined10": (10, 10, 10, 0, ""),
    "combined30": (30, 30, 30, 0, ""),
    "lost_ack": (0, 0, 0, 0, ""),
}
POLICIES = ("shared", "batch", "extended", "backoff")
SIZES = (1, 4, 12)
SEEDS = range(20)


def hit(seed, channel, ordinal, rate):
    # Stratify each ordinal over 20 seeds. Same stream across policies and group sizes.
    order = list(SEEDS)
    random.Random(f"{channel}:{ordinal}").shuffle(order)
    return order[seed] < rate // 5


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def run(args, cwd, stdin=b"", check=True, **extra):
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(cwd),
        LC_ALL="C",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="file:http",
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Lab",
        GIT_AUTHOR_EMAIL="lab@example.invalid",
        GIT_COMMITTER_NAME="Lab",
        GIT_COMMITTER_EMAIL="lab@example.invalid",
        GIT_AUTHOR_DATE="2001-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2001-01-01T00:00:00Z",
    )
    p = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**env, **extra},
        input=stdin,
        capture_output=True,
        timeout=15,
    )
    require(not check or p.returncode == 0, (args, p.stderr))
    return p


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def serve(self):
        lab = self.server.lab
        lab.http += 1
        url = urlsplit(self.path)
        if url.path not in (
            "/r.git/info/refs",
            "/r.git/git-upload-pack",
            "/r.git/git-receive-pack",
        ):
            self.send_error(404)
            return
        if lab.refuse:
            lab.refusals += 1
            self.send_error(429, "Too Many Requests")
            return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        response = run(
            ["http-backend"],
            lab.root,
            body,
            GIT_PROJECT_ROOT=str(lab.root),
            GIT_HTTP_EXPORT_ALL="1",
            PATH_INFO=url.path,
            QUERY_STRING=url.query,
            REQUEST_METHOD=self.command,
            CONTENT_TYPE=self.headers.get("Content-Type", ""),
            CONTENT_LENGTH=str(len(body)),
            REMOTE_ADDR="127.0.0.1",
            SERVER_PROTOCOL="HTTP/1.0",
        )
        if lab.drop and url.path.endswith("/git-receive-pack"):
            lab.dropped += 1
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


@contextmanager
def laboratory(size):
    with (
        tempfile.TemporaryDirectory() as d,
        HTTPServer(("127.0.0.1", 0), Backend) as server,
    ):
        server.lab = Lab(Path(d), size, server.server_port)
        server.lab.server = server
        thread = threading.Thread(
            target=server.serve_forever, args=(0.02,), daemon=True
        )
        thread.start()
        try:
            yield server.lab
        finally:
            server.shutdown()
            thread.join()


class Lab:
    def __init__(self, root, size, port):
        self.root, self.size = root, size
        self.client, self.remote = root / "client", root / "r.git"
        self.url = f"http://127.0.0.1:{port}/r.git"
        self.ops = self.http = self.refusals = self.dropped = 0
        self.refuse = self.drop = False
        for repo in (self.client, self.remote):
            run(["init", "-q", "--bare", "-b", "main", str(repo)], root)
        self.git("config", "http.receivepack", "true", repo=self.remote)
        self.initial = {f"dep{i}": self.blob(f"{i}:0") for i in range(size)}
        self.base = self.commit(self.initial, "start")
        self.git("push", str(self.remote), self.base + ":refs/heads/main")
        self.proofs = {f"proof{i}": self.blob(f"checked {i}") for i in range(size)}
        self.heads = [
            self.commit({**self.initial, k: v}, k, self.base)
            for k, v in self.proofs.items()
        ]

    def git(self, *args, body="", repo=None):
        self.ops += 1
        return run(args, repo or self.client, body.encode()).stdout.decode().strip()

    def blob(self, content):
        return self.git("hash-object", "-w", "--stdin", body=content)

    def commit(self, files, msg, *parents):
        tree = self.git(
            "mktree", body="".join(f"100644 blob {v}\t{k}\n" for k, v in files.items())
        )
        return self.git(
            "commit-tree", tree, *[a for p in parents for a in ("-p", p)], "-m", msg
        )

    def network(self, refuse, *args, drop=False):
        self.ops += 1
        self.refuse, self.drop = refuse, drop
        p = run(["-c", "http.followRedirects=false", *args], self.client, check=False)
        self.refuse = self.drop = False
        if refuse:
            require(p.returncode and b"429" in p.stderr, p.stderr)
        return p

    def files(self, oid, repo=None):
        return {
            s.split("\t")[1]: s.split()[2]
            for s in self.git("ls-tree", oid, repo=repo).splitlines()
        }

    def check(self, i, dep):
        # Synthetic checker contract: valid indexed payload, nonnegative dependency version.
        data = self.git("cat-file", "blob", dep).split(":")
        require(data[0] == str(i) and int(data[1]) >= 0, data)
        require(self.git("show", f"{self.heads[i]}:proof{i}") == f"checked {i}", i)

    def trial(self, case, seed, policy, *, read_budget=600):
        f, p, r, window, scope = CASES[case]
        rng = random.Random(seed)
        self.git("update-ref", "refs/heads/main", self.base, repo=self.remote)
        tokens = dict(self.initial)
        for i, dep in enumerate(tokens.values()):
            self.check(i, dep)
        self.ops = self.http = self.refusals = self.dropped = 0
        now = fetch = pushes = probes = races = rejects = reads = streak = 0
        builds = checks = fetch_wait = 0
        touched = set()
        events = []
        last_fault = None
        base = tip = None
        ok = False
        reason = "attempt_limit"
        start = time.perf_counter()
        batch = policy == "batch"
        limit = 10 if policy == "shared" else 20
        attempt = 0
        while attempt < limit:
            attempt += 1
            denied = (now < window and scope == "all") or hit(seed, "read", fetch, f)
            fetch += 1
            got = self.network(
                denied,
                "fetch",
                "-q",
                "--no-tags",
                self.url,
                "+refs/heads/main:refs/lab/live",
            )
            if denied:
                last_fault = now
                events.append(f"F{now}")
                reads += 1
                delay = 5
                if batch:
                    low = 60 if reads == 1 else 120
                    delay = rng.randint(low, low + low // 2)
                    fetch_wait += delay
                    if fetch_wait > read_budget:
                        reason = "read_budget"
                        break
                elif policy == "backoff":
                    delay = min(120, 10 * 2 ** (reads - 1)) + rng.randrange(6)
            else:
                require(got.returncode == 0, got.stderr)
                reads = 0
                live = self.git("rev-parse", "refs/lab/live")
                if live != base or policy in ("shared", "extended"):
                    files = self.files(live)
                    if (
                        batch
                        and any(files[k] != v for k, v in tokens.items())
                        and builds >= 5
                    ):
                        reason = "plan_limit"
                        break
                    for i, k in enumerate(tokens):
                        if files[k] != tokens[k]:
                            self.check(i, files[k])
                            checks += 1
                            touched.add(i)
                            tokens[k] = files[k]
                    base = tip = live
                    builds += 1
                    for i, (k, v) in enumerate(self.proofs.items()):
                        files[k] = v
                        tip = self.commit(files, k, tip, self.heads[i])
                    if batch and builds == 1:
                        attempt -= 1
                        continue
                    if batch and case in ("dependency30", "combined10", "combined30"):
                        continue
                denied = (now < window and scope == "write") or hit(
                    seed, "write", pushes, p
                )
                race = not denied and hit(seed, "race", pushes, r)
                pushes += 1
                if race:
                    changed = self.files(live)
                    i = races % self.size
                    key = (
                        f"dep{i}"
                        if case in ("dependency30", "combined30", "combined10")
                        else "unrelated"
                    )
                    races += 1
                    changed[key] = self.blob(f"{i}:{races}")
                    other = self.commit(changed, "competing writer", live)
                    self.git("push", "-q", str(self.remote), other + ":refs/heads/main")
                drop = case == "lost_ack" and pushes == 1
                sent = self.network(
                    denied, "push", "-q", self.url, tip + ":refs/heads/main", drop=drop
                )
                if sent.returncode == 0:
                    require(not (race or denied or drop), "unexpected successful push")
                    ok = True
                    break
                last_fault = now
                if batch or drop:
                    probes += 1
                    probe = self.network(
                        False, "ls-remote", self.url, "refs/heads/main"
                    )
                    require(probe.returncode == 0, probe.stderr)
                    if probe.stdout.split()[0].decode() == tip:
                        require(drop and self.dropped == 1, "unexpected tip")
                        events.append(f"A{now}")
                        ok = True
                        break
                if race:
                    require(
                        b"non-fast-forward" in sent.stderr
                        or b"fetch first" in sent.stderr,
                        sent.stderr,
                    )
                    events.append(f"R{now}")
                    streak = 0
                    if policy == "shared" and races > 3:
                        reason = "race_requeue"
                        break
                    delay = rng.randint(1, 3) if batch else 0
                else:
                    require(denied, sent.stderr)
                    events.append(f"P{now}")
                    rejects += 1
                    streak += 1
                    if policy == "shared" and rejects > 3:
                        reason = "throttle_defer"
                        break
                    delay = min(120, 10 * rejects)
                    if batch:
                        delay = 5 + 5 * (attempt % 4)
                    elif policy == "backoff":
                        delay = min(120, 10 * 2 ** (streak - 1)) + rng.randrange(6)
            if not batch and attempt == limit:
                break
            if policy in ("backoff", "extended") and now + delay > 600:
                reason = "time_budget"
                break
            now += delay
        wall = round(1000 * (time.perf_counter() - start), 3)
        ops = self.ops
        # Audit independently of the transport outcome. Deferred trials must be atomic, too.
        end = self.git("rev-parse", "main", repo=self.remote)
        tree = self.files(end, self.remote)
        require(
            self.refusals == rejects + sum(x.startswith("F") for x in events),
            "wrong HTTP count",
        )
        if ok:
            reason = "landed"
            require(
                end == tip and tree == {**self.files(base), **self.proofs}, "wrong tree"
            )
            require(all(tree[k] == v for k, v in tokens.items()), "stale acceptance")
            chain = self.git(
                "rev-list",
                "--first-parent",
                "--parents",
                base + ".." + end,
                repo=self.remote,
            ).splitlines()
            require(
                len(chain) == self.size
                and [s.split()[2] for s in reversed(chain)] == self.heads,
                chain,
            )
        else:
            require(not self.proofs.keys() & tree.keys(), "partial write")
        require(
            len(
                self.git(
                    "rev-list",
                    "--first-parent",
                    self.base + ".." + end,
                    repo=self.remote,
                ).splitlines()
            )
            == races + self.size * ok,
            "missing commits",
        )
        return dict(
            case=case,
            seed=seed,
            size=self.size,
            policy=policy,
            reason=reason,
            landed=self.size * ok,
            wait_s=now,
            wall_ms=wall,
            fetch=fetch,
            push=pushes,
            probe=probes,
            http=self.http,
            refused=self.refusals,
            races=races,
            builds=builds,
            git_ops=ops,
            invalidated=len(touched),
            rechecks=checks,
            stale_pending=sum(tree[k] != v for k, v in tokens.items()),
            recovery_s=now - last_fault if ok and last_fault is not None else "",
            after_window_s=now - window if window and ok else "",
            trace=" ".join(events),
        )


def block(job):
    size, seeds = job
    with laboratory(size) as lab:
        return [lab.trial(c, s, p) for s in seeds for c in CASES for p in POLICIES]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    with (
        ProcessPoolExecutor(args.jobs) as pool,
        args.output.open("w", newline="") as out,
    ):
        jobs = [(n, [s]) for s in SEEDS for n in SIZES]
        for j, rows in enumerate(pool.map(block, jobs)):
            if not j:
                writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
                writer.writeheader()
            writer.writerows(rows)
            out.flush()
            print(j + 1, len(jobs), flush=True)


if __name__ == "__main__":
    main()
