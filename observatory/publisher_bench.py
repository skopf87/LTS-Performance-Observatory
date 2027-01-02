"""Real concurrent Git clients against a loopback Git server: distributed versus single publisher.

Every machine is its own operating-system process with its own clone. Fetches, pushes,
ls-remotes, commits, process kills at the push cut, SQLite transactions and bundle
transfers are real. Waiting is compressed: `scale` upstream seconds pass per real second,
and an operation that finishes before its calibrated duration is padded up to it. So
wall-clock speeds here are not GitHub speeds; counts, collisions, grouping and losses are
the measured result. Never contacts anything but 127.0.0.1.

Both architectures run `landing_policy.landing` and get the same checked batches at the
same times, the same outside pushes, refusal draws, hang periods and time budget.
"""

import argparse
import itertools
import json
import multiprocessing
import os
import queue
import random
import resource
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .landing_lab import Backend, require, run
from .landing_policy import Rules, Tally, landing
from .landing_sim import LANE, MERGER, View, claim_home, inside, touches
from .publisher_store import Store

FILLER = 400


def git(repo, *args, body=b"", check=True, **env):
    return run(list(args), repo, body, check, **env).stdout.decode().strip()


class Server(Backend):
    """Git over HTTP with refusals, hanging pushes and dropped answers on a shared schedule."""

    protocol_version = "HTTP/1.0"

    def serve(self):
        cfg = self.server.cfg
        now = (time.time() - cfg["t0"]) * cfg["scale"]
        write = "git-receive-pack" in self.path
        actor = self.headers.get("X-Lab-Actor", "?")
        first = self.command == "GET"
        with self.server.guard:
            self.server.total["http"] += 1
            key = ("push:" if write else "read:") + actor
            self.server.total[key] = self.server.total.get(key, 0) + 1
            n = self.server.total[key]
        draw = random.Random(f"{cfg['seed']}:{key}:{n}").random()
        world = cfg["world"]
        refused = first and (
            inside(world["blackouts"], now)
            or draw < world["write_refusal" if write else "read_refusal"]
        )
        if refused:
            with self.server.guard:
                self.server.total["refused"] += 1
            self.send_error(429, "Too Many Requests")
            return
        if write and first and (inside(world["hangs"], now) or draw > 1 - world["write_hang"]):
            with self.server.guard:
                self.server.total["hung"] += 1
            time.sleep(cfg["push_cut"] / cfg["scale"] + 0.5)
            self.close_connection = True
            return
        lab = self.server.lab
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if write and not first:  # transfer and processing time between the ref list and the update
            time.sleep(float(self.headers.get("X-Lab-Delay", 0)))
        url = urlsplit(self.path)
        reply = run(
            ["http-backend"], lab.root, body,
            GIT_PROJECT_ROOT=str(lab.root), GIT_HTTP_EXPORT_ALL="1", PATH_INFO=url.path,
            QUERY_STRING=url.query, REQUEST_METHOD=self.command,
            CONTENT_TYPE=self.headers.get("Content-Type", ""), CONTENT_LENGTH=str(len(body)),
            REMOTE_ADDR="127.0.0.1", SERVER_PROTOCOL="HTTP/1.0",
            HTTP_CONTENT_ENCODING=self.headers.get("Content-Encoding", ""),
        ).stdout
        head, payload = reply.split(b"\r\n\r\n", 1)
        with self.server.guard:
            self.server.total["bytes_in"] += len(body)
            self.server.total["bytes_out"] += len(payload)
        if write and not first and draw < world["lost_answer"]:
            with self.server.guard:
                self.server.total["dropped"] += 1
            self.close_connection = True
            return
        self.send_response(200)
        for line in head.decode().splitlines():
            k, v = line.split(":", 1)
            self.send_header(k, v.strip())
        self.end_headers()
        self.wfile.write(payload)

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    do_GET = do_POST = serve


def server_main(cfg, pipe):
    from types import SimpleNamespace

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    server.daemon_threads = True
    server.cfg, server.guard = cfg, threading.Lock()
    server.lab = SimpleNamespace(root=Path(cfg["root"]))
    server.total = dict(http=0, refused=0, hung=0, dropped=0, bytes_in=0, bytes_out=0)
    pipe.send(server.server_port)
    cfg["t0"] = pipe.recv()
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    pipe.recv()
    server.shutdown()
    use = resource.getrusage(resource.RUSAGE_CHILDREN)
    server.total["backend_cpu_s"] = use.ru_utime + use.ru_stime
    pipe.send(server.total)


class Crash(Exception):
    """The machine dies here: whatever was only in its memory is gone."""


class Machine:
    """One clone plus the real execution of landing operations."""

    def __init__(self, cfg, name, kind="[batch]"):
        self.cfg, self.name, self.kind, self.tick = cfg, name, kind, None
        self.clone = Path(cfg["root"]) / f"clone-{name}.git"
        git(cfg["root"], "init", "-q", "--bare", str(self.clone))
        (self.clone / "objects/info/alternates").write_text(cfg["seed_objects"] + "\n")
        for key in ("gc.auto", "maintenance.auto"):  # no background process that outlives the trial
            git(self.clone, "config", key, "0")
        self.url = f"http://127.0.0.1:{cfg['port']}/r.git"
        self.index = self.clone / "lab.index"
        self.rng = random.Random(f"{cfg['seed']}:{name}")
        self.tally = Tally()
        self.late, self.ops = 0, 0
        self.raw = {"fetch": [], "push": [], "chain": [], "probe": []}
        self.push_cost = 0.08
        self.rechecks = 0
        self.deps = {}
        self.crash_at = None

    def now(self):
        return (time.time() - self.cfg["t0"]) * self.cfg["scale"]

    def sleep_until(self, real):
        self.ops += 1
        real = min(real, self.cfg["t0"] + self.cfg["horizon"] / self.cfg["scale"] + 0.05)
        self.late += real - time.time() < -0.05
        while (left := real - time.time()) > 0:
            time.sleep(min(left, 0.05) if self.tick else left)
            if self.tick:
                self.tick()

    def net(self, *args, cut=None, delay=0.0):
        started = time.time()
        cmd = ["git", "-c", "http.followRedirects=false", "-c", f"http.extraHeader=X-Lab-Actor: {self.name}", "-c", f"http.extraHeader=X-Lab-Delay: {delay:.4f}", *args]
        env = dict(
            PATH=os.environ["PATH"], HOME=str(self.clone), LC_ALL="C", GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="http", GIT_TERMINAL_PROMPT="0",
            NO_PROXY="*", no_proxy="*",
        )
        p = subprocess.Popen(cmd, cwd=self.clone, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            out, err = p.communicate(timeout=cut or 60)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            return None, b"", b"cut", time.time() - started
        return p.returncode, out, err, time.time() - started

    def dep_of(self, commit, batch):
        return git(self.clone, "rev-parse", f"{commit}:deps/d{batch}")

    def chain(self, members, base, made):
        """One merge commit per member on `base`, second parent the member's head, dated `made`: upstream
        commits when its read or plan ends, and the gap of everybody else counts from that time. One Git
        process whatever the size, so that a large group does not pay for the compressed clock."""
        feed, parent = [], base
        # Like any push, this one may change what somebody else's plan has read.
        cfg, name, now = self.cfg, f"{self.cfg['seed']}:{members[0]}", self.now()
        hit = [b for t, _, b in cfg["arrivals"] if t <= now and b not in members and touches(name, b, cfg["world"]["touch"])]
        for i, b in enumerate(members, 1):
            item = self.cfg["batches"][str(b)]
            text = f"{self.kind} {b} @{made:.3f} by {self.name}"
            feed.append(
                f"commit refs/lab/chain\nmark :{i}\ncommitter lab <lab@localhost> {int(time.time())} +0000\n"
                f"data {len(text)}\n{text}\nfrom {parent}\nmerge {item['head']}\nM 100644 {item['proof']} proofs/p{b}\n"
                + "".join(f"M 100644 inline deps/d{x}\ndata {len(f'{x}:{name}')}\n{x}:{name}\n" for x in (hit if i == 1 else ())) + "\n"
            )
            parent = f":{i}"
        git(self.clone, "fast-import", "--quiet", "--force", "--date-format=raw", body="".join(feed).encode())
        return git(self.clone, "rev-parse", "refs/lab/chain")

    def renew(self, batch, base):
        """A plan holds for the main it is made on, whatever changed since the check."""
        if batch in self.deps and (dep := self.dep_of(base, batch)) != self.deps[batch]:
            self.recheck(batch, dep)

    def recheck(self, batch, dep):
        """The synthetic checker again, on the dependency now on main. Its time is in `replan`."""
        value = git(self.clone, "cat-file", "blob", dep)
        require(value.split(":")[0] == str(batch), (batch, value))
        self.rechecks += 1
        self.deps[batch] = dep
        with open(Path(self.cfg["root"]) / "checks.log", "a") as f:
            f.write(json.dumps([batch, dep, self.name]) + "\n")

    def land(self, members, rules, before_push=None, planned_on=None):
        cfg, times, rng, scale = self.cfg, self.cfg["times"], self.rng, self.cfg["scale"]
        gen = landing(members, rules, rng, self.tally, self.now, planned_on is not None)
        value, base, tip, tried = None, planned_on, None, []
        while True:
            try:
                op = gen.send(value)
            except StopIteration as stop:
                return stop.value, tip
            value, began = None, time.time()
            if self.crash_at is not None and self.now() >= self.crash_at:
                self.crash_at = None
                raise Crash
            if self.now() >= cfg["horizon"]:  # the time budget ends for everybody at once
                if tried and on_main(self, tried[-1]):
                    return True, tried[-1]
                return None, tip
            if op[0] == "sleep":
                self.sleep_until(began + op[1] / scale)
            elif op[0] == "read":
                took = rng.choice(times["read"]) / scale
                code, _, err, raw = self.net("fetch", "-q", "--no-tags", self.url, "+refs/heads/main:refs/lab/live")
                if code:
                    require(b"error: 429" in err, err)
                    self.sleep_until(began + 1 / scale)
                    continue
                self.raw["fetch"].append(raw)
                live = git(self.clone, "rev-parse", "refs/lab/live")
                lane = merger = None
                for line in git(self.clone, "log", "--first-parent", "-n", "60", "--format=%s", live).splitlines():
                    kind, at = line.split(" ")[0], float(line.split("@")[1].split(" ")[0])
                    if kind in ("[batch]", "[site]") and lane is None:
                        lane = at
                    if kind == "[merge]" and merger is None:
                        merger = at
                touched = []
                if base is not None and (live != base or tip is None):
                    t = time.time()
                    touched = [b for b in members if b in self.deps and self.dep_of(live, b) != self.deps[b]]
                    rest = [b for b in members if b not in touched]
                    if not touched or rules.split and rest:
                        tip = self.chain(rest, live, max(self.now(), (began + took - cfg["t0"]) * scale))  # group_rebase
                    self.raw["chain"].append(time.time() - t)
                base = live
                # Before the wait: one Git process per earlier push would otherwise cost compressed time.
                landed = any(run(["merge-base", "--is-ancestor", x, live], self.clone, check=False).returncode == 0 for x in tried)
                self.sleep_until(began + took)
                value = View(live, lane, merger, touched, landed)
            elif op[0] == "plan":
                for b in members:
                    self.renew(b, base)
                began = time.time()
                took = (rng.choice(times["replan" if op[2] else "plan_base"]) + times["plan_member"] * len(members)) / scale
                tip = self.chain(members, base, max(self.now(), (began + took - cfg["t0"]) * scale))
                self.raw["chain"].append(time.time() - began)
                self.sleep_until(began + took)
            elif op[0] == "push":
                window = min(rng.choice(times["push"]), rules.push_cut) / scale
                notice = min(rng.choice(times["notice"]) / scale, window)
                if before_push:
                    before_push(base, tip, members)
                tried.append(tip)
                # Calibrated checks first, then the real push: its ref list is read at `notice`, the
                # server applies it at `window`. Git itself decides between the two kinds of refusal.
                self.sleep_until(began + notice - self.push_cost / 2)
                left = max(0.0, window - notice - self.push_cost / 2)
                cut = max(1.0, rules.push_cut / scale)
                code, _, err, raw = self.net("push", "-q", self.url, f"{tip}:refs/heads/main", cut=cut, delay=left)
                if code is None:
                    value = "hang"
                elif code == 0:
                    value = "ok"
                elif b"error: 429" in err:
                    value = "refused"
                    self.sleep_until(began + window)
                elif any(x in err for x in (b"fetch first", b"non-fast-forward", b"cannot lock ref", b"failed to update ref", b"incorrect old value")):
                    value = "race"
                else:
                    value = "lost"
                if code is not None and raw >= left:  # Git refuses a stale tip before the server's delay
                    self.raw["push"].append(raw - left)
                    self.push_cost += 0.2 * (raw - left - self.push_cost)
                if value == "race":
                    value = "race_external"  # whose push won is not split here
            elif op[0] == "probe":
                code, out, _, raw = self.net("ls-remote", self.url, "refs/heads/main")
                self.raw["probe"].append(raw)
                value = code == 0 and out.split()[:1] == [tip.encode()]
                self.sleep_until(began + times["probe"] / scale)

    def report(self, **extra):
        own, kids = (resource.getrusage(w) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
        t = {k: v for k, v in vars(self.tally).items()}
        return dict(
            name=self.name, tally=t, late=self.late, ops=self.ops, rechecks=self.rechecks,
            cpu_s=own.ru_utime + own.ru_stime + kids.ru_utime + kids.ru_stime,
            peak_rss_kb=own.ru_maxrss, raw=self.raw, **extra,
        )


def on_main(machine, tip):
    """Ancestry on a fresh read: an unclear push may have landed, and others may have pushed since."""
    machine.tally.reads += 1
    code, *_ = machine.net("fetch", "-q", "--no-tags", machine.url, "+refs/heads/main:refs/lab/live")
    if code:
        return None
    rc = run(["merge-base", "--is-ancestor", tip, "refs/lab/live"], machine.clone, check=False).returncode
    require(rc in (0, 1), "ancestry probe failed")
    return rc == 0


def shard_main(cfg, m, out):
    """Distributed: a machine lands what it checked, one group at a time."""
    me = Machine(cfg, f"m{m}")
    rules = Rules(**cfg["rules"])
    mine = [(t, b) for t, s, b in cfg["arrivals"] if s == m]
    if cfg["absorb"]:  # the site lanes' claims, one by one, as in the simulation
        mine += [(t + cfg["times"]["handoff"], b) for k, lane in enumerate(cfg["lanes"]) for i, (t, b) in enumerate(lane) if claim_home(k, i, cfg["machines"]) == m]
        mine.sort()
    checks = lambda batches: [b for b in batches if cfg["batches"][str(b)]["dep"]]
    again, group, done, tips = [], [], [], []
    outage = cfg["world"]["outage"] if m == 0 else None
    me.crash_at = outage[0] if outage else None
    horizon, lost, checked_at = cfg["horizon"], 0, {}

    def forget(batches):
        """Their checks are gone; upstream's retry time counts from the start of the check."""
        nonlocal lost
        lost += len(checks(batches))
        for b in batches:
            me.deps.pop(b, None)
            again.append((max(me.now(), checked_at[b] - cfg["recheck"] + rules.retry_after) + cfg["recheck"], b))
        again.sort()

    def landed(tip):
        while (state := on_main(me, tip)) is None:  # refused: not knowing is not "no"
            time.sleep(60 / cfg["scale"])
        return state

    wait_start(cfg)
    while me.now() < horizon:
        now = me.now()
        fresh = []
        for source in (mine, again):
            while source and source[0][0] <= now:
                fresh.append(source.pop(0))
        for t, b in sorted(fresh):
            if checks([b]):
                me.deps.setdefault(b, cfg["batches"][str(b)]["dep"])
            group.append((t, b))  # the group wait counts from the check, also for one made during a landing
            checked_at[b] = t
        if me.crash_at is not None and now >= me.crash_at:  # down between two landings
            me.crash_at = None
            time.sleep(max(0, (outage[1] - now) / cfg["scale"]))
            forget([b for _, b in group])
            group = []
            continue
        due = group and (len(group) >= rules.group_max or now - group[0][0] >= rules.group_wait)
        if not due:
            time.sleep(0.01)
            continue
        members, group = [b for _, b in group[: rules.group_max]], group[rules.group_max:]
        whole = list(members)
        try:
            ok, tip = me.land(members, rules, lambda base, tip, ms: tips.append((tip, list(ms))))
            group = [(checked_at[b], b) for b in whole if b not in members] + group
        except Crash:  # unlanded checks were only on this machine; what landed is found on main
            time.sleep(max(0, (outage[1] - me.now()) / cfg["scale"]))
            ok = False
            members, group = whole + [b for _, b in group], []
            found = next((ms for old, ms in reversed(tips) if landed(old)), [])
            done += found
            members = [b for b in members if b not in found]
            tips.clear()
        if not ok:  # group_took_late / late_look
            for old, ms in reversed(tips):
                if ms == members and landed(old):
                    ok = True
                    break
        tips.clear()
        if ok:
            done += members
        elif ok is None:
            break
        elif rules.keep:
            group = [(checked_at[b], b) for b in members] + group
        else:
            forget(members)
    out.put(me.report(done=checks(done), lost=lost))


def checker_main(cfg, m, out, work=None):
    """Single publisher: a checker hands over the verdict and a bundle, then goes on checking.
    With `work`, an outside site lane does the same with its claims."""
    me = Machine(cfg, f"lane{m}" if work else f"m{m}")
    arrivals = [(t, m, b) for t, b in work] if work else cfg["arrivals"]
    store = Store(Path(cfg["root"]) / "queue.db")
    spool = Path(cfg["root"]) / "spool"
    costs, size = [], 0
    wait_start(cfg)
    for t, s, b in arrivals:
        if s != m or t >= cfg["horizon"]:
            continue
        me.sleep_until(cfg["t0"] + t / cfg["scale"])
        began, item = time.time(), cfg["batches"][str(b)]
        part, final = spool / f"{b}.part", spool / f"{b}.bundle"
        git(me.clone, "update-ref", f"refs/heads/b{b}", item["head"])
        git(me.clone, "bundle", "create", "-q", str(part), f"refs/heads/b{b}", f"^{cfg['base']}")
        with open(part, "rb") as f:
            os.fsync(f.fileno())
        os.replace(part, final)
        folder = os.open(spool, os.O_RDONLY)
        os.fsync(folder)
        os.close(folder)
        size += final.stat().st_size
        require(store.submit(b, item["head"], f"proofs/p{b}", item["proof"], f"deps/d{b}", item["dep"], me.name, t), "lost submit")
        costs.append(time.time() - began)
    out.put(me.report(done=[], lost=0, handoff_s=costs, handoff_bytes=size))


def publisher_main(cfg, out):
    me = Machine(cfg, "publisher")
    rules = Rules(**cfg["rules"])
    store = Store(Path(cfg["root"]) / "queue.db")
    spool = Path(cfg["root"]) / "spool"
    wait_start(cfg)
    horizon, outage = cfg["horizon"], cfg["world"]["outage"]
    epoch = store.acquire("publisher", me.now(), 1e9)
    got, restart_s, samples = set(), [], []
    me.crash_at = outage[0] if outage else None

    def crash():
        """Plans and read state lived in the process; the queue and the intent did not."""
        nonlocal epoch
        slots.clear()
        me.deps.clear()
        time.sleep(max(0, (outage[1] - me.now()) / cfg["scale"]))
        epoch = store.acquire("publisher", me.now(), 1e9)
        recover()

    def recover():
        began = time.time()
        for a in store.unresolved(epoch):
            state = on_main(me, a["tip"])
            while state is None:
                time.sleep(60 / cfg["scale"])
                state = on_main(me, a["tip"])
            store.resolve(epoch, a["id"], state, me.now())
        restart_s.append(time.time() - began)

    number = itertools.count()
    planners, slots = cfg.get("planners", 0), []
    me.tick = (lambda: plan_ahead()) if planners else None

    def due(now):
        held = {r["id"] for x in slots for r in x[0]} | busy
        rows = [r for r in store.ready(rules.group_max + len(held), now) if r["id"] not in held][: rules.group_max]
        if rows and (len(rows) >= rules.group_max or now - rows[0]["checked_at"] >= rules.group_wait):
            return rows
        return []

    def plan_ahead():
        """Up to `planners` groups are planned beside the landing; the plan's base is main as read now."""
        now = me.now()
        while len([x for x in slots if x[1] > now]) < planners:
            rows = due(now)
            if not rows:
                return
            me.tally.reads += 1
            cost = me.rng.choice(cfg["times"]["read"]) + me.rng.choice(cfg["times"]["plan_base"]) + cfg["times"]["plan_member"] * len(rows)
            slot = [rows, now + cost, None]
            slots.append(slot)
            # Beside the landing, as a planning process of its own would read: it must not delay a push.
            threading.Thread(target=plan_base, args=(slot, next(number)), daemon=True).start()

    def plan_base(slot, n):
        ref = f"refs/lab/plan{n}"
        me.net("fetch", "-q", "--no-tags", me.url, f"+refs/heads/main:{ref}")
        slot[2] = run(["rev-parse", "-q", "--verify", ref], me.clone, check=False).stdout.decode().strip() or cfg["base"]

    def take(rows):
        for r in rows:
            if r["pr"] not in got:
                git(me.clone, "fetch", "-q", "--no-tags", str(spool / f"{r['pr']}.bundle"), f"refs/heads/b{r['pr']}:refs/heads/b{r['pr']}")
                require(git(me.clone, "rev-parse", f"refs/heads/b{r['pr']}") == r["head"], "bundle differs from the receipt")
                got.add(r["pr"])
            if r["dep_blob"]:  # site claims carry none
                me.deps.setdefault(r["pr"], r["dep_blob"])

    busy = set()
    while me.now() < horizon:
        now = me.now()
        samples.append((round(now), store.counts()["ready"]))
        if me.crash_at is not None and now >= me.crash_at:
            me.crash_at = None
            crash()
            continue
        if planners:
            plan_ahead()
        slot = next((x for x in slots if x[1] <= now and x[2]), None) if planners else None
        if planners:
            if slot is None:
                time.sleep(0.01)
                continue
            slots.remove(slot)
            rows, based = slot[0], slot[2]
            for other in [x for x in slots if x[1] <= now and x[2]]:
                if len(rows) + len(other[0]) <= rules.group_max:
                    slots.remove(other)
                    rows = rows + other[0]
        else:
            rows, based = due(now), None
            if not rows:
                time.sleep(0.01)
                continue
        take(rows)
        members, ids = [r["pr"] for r in rows], {r["pr"]: r["id"] for r in rows}
        open_attempt = []

        def intent(base, tip, ms):
            for a in open_attempt:  # the last one failed and its probe saw another tip
                store.resolve(epoch, a, False, me.now())
            open_attempt[:] = [store.begin_attempt(epoch, base, tip, [ids[b] for b in ms], me.now())]

        busy.update(ids.values())
        if based:
            for b in members:
                me.renew(b, based)
        try:
            ok, tip = me.land(members, rules, intent, based)
        except Crash:
            busy.clear()
            crash()
            continue
        busy.clear()
        if open_attempt and ok:  # confirmed by answer, probe or ancestry; maybe an earlier tip
            store.resolve(epoch, open_attempt[0], True, me.now())
        elif open_attempt:
            recover()
    out.put(me.report(done=[r["pr"] for r in store.batches("published") if r["dep_blob"]], lost=0, recover_s=restart_s, queue=samples[:: max(1, len(samples) // 400)]))


def lane_main(cfg, k, out):
    """An outside site lane: another real client that waits for the same gap and retries alike."""
    me = Machine(cfg, f"lane{k}", "[site]")
    rules, waits = Rules(**cfg["rules"]), []
    wait_start(cfg)
    for ready, item in cfg["lanes"][k]:
        me.sleep_until(cfg["t0"] + ready / cfg["scale"])
        while me.now() < cfg["horizon"]:
            tips = []
            ok, _ = me.land([item], rules, lambda base, tip, ms: tips.append(tip), cfg["base"])
            if ok or any(on_main(me, t) for t in tips):
                waits.append(me.now() - ready)
                break
    out.put(me.report(lane_waits=waits))


def external_main(cfg, out):
    """Every other writer: pushes at the scheduled moments, straight into the remote."""
    repo = Path(cfg["root"]) / "external.git"
    git(cfg["root"], "init", "-q", "--bare", str(repo))
    (repo / "objects/info/alternates").write_text(cfg["seed_objects"] + "\n")
    for key in ("gc.auto", "maintenance.auto"):
        git(repo, "config", key, "0")
    remote, made, retries = cfg["remote"], 0, 0
    env = dict(GIT_INDEX_FILE=str(repo / "x.index"))
    wait_start(cfg)
    for i, (t, kind, targets) in enumerate(cfg["external"]):
        left = cfg["t0"] + t / cfg["scale"] - time.time()
        if left > 0:
            time.sleep(left)
        while True:
            git(repo, "fetch", "-q", "--no-tags", remote, "+refs/heads/main:refs/lab/live")
            live = git(repo, "rev-parse", "refs/lab/live")
            git(repo, "read-tree", live, **env)
            for path, text in [(f"other/x{i}", f"x{i}")] + [(f"deps/d{b}", f"{b}:x{i}") for b in targets]:
                blob = git(repo, "hash-object", "-w", "--stdin", body=text.encode())
                git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", **env)
            lag = cfg["times"]["lane_lag"] if kind == LANE else 0
            tip = git(repo, "commit-tree", git(repo, "write-tree", **env), "-p", live, "-m", f"[{'site' if kind == LANE else 'merge'}] ext{i} @{t - lag:.3f} by outside")
            p = run(["push", "-q", remote, f"{tip}:refs/heads/main"], repo, check=False)
            if p.returncode == 0:
                made += 1
                break
            retries += 1
    out.put(dict(name="external", made=made, retries=retries))


def wait_start(cfg):
    ready = Path(cfg["root"]) / "ready"
    (ready / str(os.getpid())).touch()
    gate = Path(cfg["root"]) / "start"
    while not gate.exists():
        time.sleep(0.005)
    cfg["t0"] = float(gate.read_text())
    time.sleep(max(0, cfg["t0"] - time.time()))


def audit(cfg):
    """From the bare remote alone: what is on main, once, unchanged, on a dependency that was checked."""
    remote = cfg["remote"]
    heads = {v["head"]: int(k) for k, v in cfg["batches"].items()}
    checked = {(int(k), v["dep"]) for k, v in cfg["batches"].items()}
    log = Path(cfg["root"]) / "checks.log"
    if log.exists():
        checked |= {(b, dep) for b, dep, _ in map(json.loads, log.read_text().splitlines())}
    published, claimed_at, duplicates, stale, outside, claims = {}, {}, 0, 0, 0, 0
    landings = []
    lines = git(remote, "log", "--first-parent", "--reverse", "--format=%H|%P|%s", "main").splitlines()[1:]
    for line in lines:
        commit, parents, subject = line.split("|")
        second = parents.split()[1:]
        at = float(subject.split("@")[1].split(" ")[0])
        if not second:
            outside += 1
            continue
        b = heads[second[0]]
        duplicates += b in published or b in claimed_at
        if not cfg["batches"][str(b)]["dep"]:
            claims += 1
            claimed_at[b] = at
            continue
        published[b] = at
        proof, dep = git(remote, "rev-parse", f"{commit}:proofs/p{b}", f"{commit}:deps/d{b}").split()
        require(proof == cfg["batches"][str(b)]["proof"], "proof bytes differ")
        stale += (b, dep) not in checked
        landings.append((b, subject.split(" by ")[1]))
    return dict(published=published, duplicates=duplicates, stale=stale, outside=outside, claims=claims, claimed_at=claimed_at, writers=landings)


def bench(architecture, spec):
    """spec: machines, horizon, arrivals [(t, machine, batch)], external [(t, kind, touched batches)], world, times, rules, scale, seed."""
    with tempfile.TemporaryDirectory(prefix="publisher-bench-") as root:
        root = Path(root)
        remote = root / "r.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(remote))
        git(remote, "config", "http.receivepack", "true")
        git(remote, "config", "gc.auto", "0")
        git(remote, "config", "receive.autogc", "false")
        ids = sorted(b for _, _, b in spec["arrivals"])
        env = dict(GIT_INDEX_FILE=str(root / "seed.index"))
        feed, blobs = [], {}
        for b in ids:
            for kind, text in (("dep", f"{b}:0"), ("proof", f"checked {b}\n" + random.Random(b).randbytes(1500).hex())):
                blobs[b, kind] = git(remote, "hash-object", "-w", "--stdin", body=text.encode())
            feed.append(f"100644 {blobs[b, 'dep']}\tdeps/d{b}")
        filler = git(remote, "hash-object", "-w", "--stdin", body=b"filler")
        feed += [f"100644 {filler}\tfill/{i % 20}/f{i}" for i in range(FILLER)]
        git(remote, "update-index", "--add", "--index-info", body=("\n".join(feed) + "\n").encode(), **env)
        base = git(remote, "commit-tree", git(remote, "write-tree", **env), "-m", "[start] base @-9999 by lab")
        batches = {}
        claims = [item for lane in spec["lanes"] for _, item in lane]
        for b in claims:
            blobs[b, "proof"] = git(remote, "hash-object", "-w", "--stdin", body=f"claim {b}".encode())
            blobs[b, "dep"] = ""
        for b in ids + claims:
            git(remote, "read-tree", base, **env)
            git(remote, "update-index", "--add", "--cacheinfo", f"100644,{blobs[b, 'proof']},proofs/p{b}", **env)
            head = git(remote, "commit-tree", git(remote, "write-tree", **env), "-p", base, "-m", f"head {b}")
            batches[str(b)] = dict(head=head, proof=blobs[b, "proof"], dep=blobs[b, "dep"])
        # Checkers start with the pull-request heads, as they do after a check. The publisher gets a
        # clone with main's base only, so every head has to reach it through the handoff.
        seed, bare = root / "seed.git", root / "base.git"
        for target in (seed, bare):
            git(root, "init", "-q", "--bare", str(target))
        git(remote, "update-ref", "refs/heads/main", base)
        git(bare, "fetch", "-q", str(remote), "refs/heads/main:refs/heads/main")
        subprocess.run(["cp", "-r", str(remote / "objects") + "/.", str(seed / "objects")], check=True)
        # The remote must not already have the proofs either: rebuild it from the base.
        git(root, "init", "-q", "--bare", "-b", "main", str(root / "fresh.git"))
        git(root / "fresh.git", "fetch", "-q", str(remote), "refs/heads/main:refs/heads/main")
        for k, v in (("http.receivepack", "true"), ("gc.auto", "0"), ("receive.autogc", "false")):
            git(root / "fresh.git", "config", k, v)
        subprocess.run(["rm", "-rf", str(remote)], check=True)
        (root / "fresh.git").rename(remote)
        (root / "ready").mkdir()
        (root / "spool").mkdir()
        cfg = dict(spec, root=str(root), remote=str(remote), base=base, batches=batches, push_cut=spec["rules"].get("push_cut", 150))
        cfg["seed_objects"] = str(seed / "objects")
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        server = ctx.Process(target=server_main, args=(cfg, child), daemon=True)
        server.start()
        cfg["port"] = parent.recv()
        out = ctx.Queue()
        if architecture == "distributed":
            jobs = [(shard_main, (cfg, m, out)) for m in range(spec["machines"])]
        else:
            Store(root / "queue.db", create=True).close()
            lean = dict(cfg, seed_objects=str(bare / "objects"))
            jobs = [(checker_main, (cfg, m, out)) for m in range(spec["machines"])] + [(publisher_main, (lean, out))]
        if spec.get("absorb"):
            jobs += [] if architecture == "distributed" else [(checker_main, (cfg, k, out, lane)) for k, lane in enumerate(cfg["lanes"]) if lane]
        else:
            jobs += [(lane_main, (cfg, k, out)) for k in range(len(cfg["lanes"]))]
        jobs.append((external_main, (cfg, out)))
        procs = [ctx.Process(target=f, args=a, daemon=True) for f, a in jobs]
        for p in procs:
            p.start()
        deadline = time.time() + 120
        while len(list((root / "ready").iterdir())) < len(procs):
            require(time.time() < deadline and all(p.is_alive() for p in procs), "a machine did not start")
            time.sleep(0.02)
        t0 = time.time() + 0.5
        (root / "start.part").write_text(repr(t0))
        (root / "start.part").rename(root / "start")
        parent.send(t0)
        reports, end = [], t0 + spec["horizon"] / spec["scale"] + 120
        while len(reports) < len(procs):
            try:
                reports.append(out.get(timeout=1))
            except queue.Empty:
                require(time.time() < end and not any(p.exitcode for p in procs), "a machine failed or hung")
        wall = time.time() - t0
        for p in procs:
            p.join(30)
            require(p.exitcode == 0, f"exit {p.exitcode}")
        parent.send("stop")
        http = parent.recv()
        server.join(10)
        seen = audit(cfg)
        queue_bytes = sum(f.stat().st_size for f in root.glob("queue.db*"))
        return summary(architecture, spec, reports, http, seen, wall, queue_bytes)


def summary(architecture, spec, reports, http, seen, wall, queue_bytes):
    from .landing_sim import percentile

    horizon = spec["horizon"]
    ready = {b: t for lane in spec["lanes"] for t, b in lane}
    by_name = {r["name"]: r for r in reports}
    landers = [r for r in reports if r["name"][0] == "m" and architecture == "distributed" or r["name"] == "publisher"]
    total = {k: sum(r["tally"][k] for r in landers) for k in ("reads", "probes", "pushes", "races_external", "hangs", "write_refusals", "read_refusals", "lost_answers", "landings", "abandoned_groups", "gap_wait", "yield_wait")}
    checked = {b: t for t, _, b in spec["arrivals"] if t <= horizon}
    done = {b: t for b, t in seen["published"].items()}
    # A landing that began before the horizon may end just after it; count both arms alike.
    done = {b: t for b, t in done.items() if t <= horizon}
    claimed = {b for r in landers for b in r["done"]}
    waits = [done[b] - checked[b] for b in done]
    everything = [min(done.get(b, horizon), horizon) - t for b, t in checked.items()]
    hours = horizon / 3600
    raw = {k: sorted(x for r in landers for x in r["raw"][k]) for k in ("fetch", "push", "chain", "probe")}
    handoff = sorted(x for r in reports for x in r.get("handoff_s", []))
    return dict(
        architecture=architecture, seed=spec["seed"], case=spec.get("case", ""), machines=spec["machines"],
        arrived=len(checked), published=len(done), pending=len(checked) - len(done),
        groups=total["landings"], groups_hour=total["landings"] / hours, batches_hour=len(done) / hours,
        reads=total["reads"], reads_per_batch=total["reads"] / len(done) if done else None,
        reads_per_landing=total["reads"] / total["landings"] if total["landings"] else None,
        pushes=total["pushes"], races=total["races_external"], hangs=total["hangs"],
        write_refusals=total["write_refusals"], read_refusals=total["read_refusals"], lost_answers=total["lost_answers"],
        abandoned_groups=total["abandoned_groups"], lost_checks=sum(r.get("lost", 0) for r in reports),
        rechecks=sum(r.get("rechecks", 0) for r in reports),
        wait_p50=percentile(waits, 0.5), wait_p95=percentile(waits, 0.95), wait_p99=percentile(waits, 0.99),
        restricted_wait=sum(everything) / len(everything) if everything else None,
        restricted_p95=percentile(everything, 0.95),
        duplicates=seen["duplicates"], stale=seen["stale"], unconfirmed=len(set(seen["published"]) - claimed),
        false_claims=len(claimed - set(seen["published"])),
        lane_landings=seen["claims"], lane_wait_p50=percentile([at - ready[b] for b, at in seen["claimed_at"].items()], 0.5),
        outside_pushes=seen["outside"], outside_retries=by_name["external"]["retries"],
        http=http["http"], http_refused=http["refused"], bytes_in=http["bytes_in"], bytes_out=http["bytes_out"],
        client_cpu_s=sum(r.get("cpu_s", 0) for r in reports), server_cpu_s=http["backend_cpu_s"],
        peak_rss_kb=max(r.get("peak_rss_kb", 0) for r in reports), queue_bytes=queue_bytes,
        handoff_bytes=sum(r.get("handoff_bytes", 0) for r in reports),
        handoff_ms_p50=1000 * percentile(handoff, 0.5) if handoff else None,
        handoff_ms_p95=1000 * percentile(handoff, 0.95) if handoff else None,
        recover_ms=[round(1000 * x, 1) for r in reports for x in r.get("recover_s", [])],
        **{f"{k}_ms_p50": 1000 * percentile(v, 0.5) if v else None for k, v in raw.items()},
        late_ops=sum(r.get("late", 0) for r in landers), timed_ops=sum(r.get("ops", 0) for r in landers),
        wall_s=wall, horizon=horizon, scale=spec["scale"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("architecture", choices=("distributed", "single"))
    a = parser.parse_args()
    json.dump(bench(a.architecture, json.loads(a.spec.read_text())), sys.stdout)
