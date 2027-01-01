"""Offline branch probes for four pinned tools. Supply a local tools directory."""

import ast
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from .landing_lab import Backend, laboratory, require

PIN = "ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba"
DIGEST = {
    "batch_lib.sh": "60f6118ea8bf7b07264790d7270733fa0e6b007cdb4b54d39a54fd033c1e0b4b",
    "batch_pr.sh": "99e9154925a2e2601a110ee87c25f24b62ae736a6ab8874cdada17466d8943cf",
    "git_merge.sh": "068a5fd9f1edbce2cadb5683df981c3ff432f9b6964dc73bc1d6740b37581762",
    "rest_merge.py": "11b51d80ae879edbc07bc2268703acec7be32956e6bd6f88cbbbeb1b31add87b",
}


def probe_rest(source, folder):
    # Execute only the reviewed functions; no imports or real HTTP transport.
    defs = [
        n
        for n in ast.parse(source).body
        if isinstance(n, ast.FunctionDef)
        and n.name in ("series", "problem", "merged_as", "fresh", "refuse")
    ]
    head, main, merged, blob = [c * 40 for c in "abcd"]
    path = "proofs/X.lean"
    control = folder / "switch"
    control.write_text("on 9999999999 60")
    for status, expected, calls in [
        (429, "stop", 1),
        (409, "done", 2),
        (405, "done", 2),
        (200, "done", 1),
        (503, "done", 1),
        (502, "done", 1),
        (422, "done", 1),
    ]:
        said = dict(
            number=1,
            state="open",
            draft=False,
            base=dict(ref="main"),
            head=dict(sha=head),
            changed_files=1,
            merged=False,
            merge_commit_sha=merged,
        )
        record = dict(
            sha=merged,
            parents=[dict(sha=main), dict(sha=head)],
            files=[dict(filename=path, status="added", sha=blob)],
            commit=dict(message="Proof (#1)"),
        )
        api = SimpleNamespace(
            end=500,
            repository="local",
            main=lambda: main,
            get=lambda key: said.copy() if key.startswith("pulls/") else record,
        )
        env = dict(
            OMA_REST_MERGE_CLOCK=str(folder / "clock"),
            OMA_REST_MERGE_REFUSED=str(folder),
        )
        messages, answers, waits = [], {}, []

        def put(*args, **kw):
            require(args[2] == "PUT" and args[3]["sha"] == head, args)
            if status in (200, 503):
                said.update(merged=True, state="closed")
            return status, b"", dict(sha=merged, merged=True) if status == 200 else {}

        ns = dict(
            os=SimpleNamespace(
                environ=env, path=os.path, stat=os.stat, makedirs=os.makedirs
            ),
            re=re,
            sys=sys,
            time=SimpleNamespace(
                time=lambda: 1, monotonic=lambda: 1, sleep=waits.append
            ),
            LANES=100,
            PAUSE=2,
            OID=re.compile("[0-9a-f]{40}"),
            PATH=re.compile("proofs/X.lean"),
            built=lambda *a: ("Proof (#1)", "", blob),
            content_left=lambda n: 100,
            number=lambda k, v: v,
            content_sent=lambda: None,
            say=lambda *a: messages.append(a),
            ask=put,
        )
        exec(
            compile(ast.Module(body=defs, type_ignores=[]), "rest_merge.py", "exec"), ns
        )
        result = ns["series"](
            api,
            folder,
            main,
            control,
            [(merged, "1", head, path, "r", control)],
            answers,
        )
        require((result, answers) == (expected, {status: calls}), (result, answers))
        if status in (200, 503):
            require(messages == [("OK", "r", merged)], messages)
        if status in (409, 405, 422, 502):
            require(messages == [("DEFER", "r")], messages)
        if status == 502:
            require(waits[-4:] == [2, 4, 6, 8], waits)
        if status == 429:
            require(not messages, messages)
        (folder / f"1.{head}").unlink(missing_ok=True)
        print("REST", status, result, answers, messages)


def bash(source, cwd, *args):
    return subprocess.run(
        ["bash", "-c", source, "lab", *args],
        cwd=cwd,
        env=dict(
            PATH=os.environ["PATH"],
            HOME=str(cwd),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ALLOW_PROTOCOL="file",
            LC_ALL="C",
        ),
        timeout=15,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def probe_loop(lines):
    """Run the pinned --land-group planning/push loop against actual local Git."""
    harness = (
        """
WS=$PWD; BC=$PWD/slot; GMR_HOLD=0; GMR_TIP=""
if [[ -n $BATCH_LAND_ONE ]]; then
    echo "proof$1" >> "$PWD/slot.group.paths"
    cat "$PWD/member$1"
    exit 0
fi
echo 0 > clock
sleep() { echo $(( $(cat clock) + $1 )) > clock; }
gmr_fetch() { git fetch -q --no-tags origin +refs/heads/main:refs/batch/main; }
land_pause() { return 1; }
group_took_late() { return 1; }
publisher_lanes_on() { return 1; }
merger_yield_for() { echo 0; }
gap_wait_for() { echo 0; }
group_open_same() { return 0; }
land_yield_capped() { return 1; }
reserve_before_push() { return 0; }
group_tried() { return 0; }
git_read() { "$@"; }
catalogue_files() { :; }
prerequisite_of() { return 1; }
"""
        + lines("batch_lib.sh", 3185, 3224)
        + lines("batch_pr.sh", 634, 739)
        + """
echo "$merged $attempts $(cat clock)"
"""
    )
    for mode, expected in [
        ("baseline", (1, 1, 0)),
        ("ack", (1, 1, 0)),
        ("race", (1, 2, None)),
        ("60", (1, 6, 60)),
        ("180", (1, 16, 195)),
        ("300", (0, 20, 250)),
    ]:
        with laboratory(8) as lab:
            lab.git("remote", "add", "origin", lab.url)
            lab.http = lab.refusals = lab.dropped = 0
            lab.refuse = lab.drop = False
            script = lab.client / "loop.sh"
            script.write_text(harness)
            files = lab.initial.copy()
            tip = lab.base
            for i, (name, blob) in enumerate(lab.proofs.items()):
                lab.check(i, files[f"dep{i}"])
                files[name] = blob
                tip = lab.commit(files, name, tip, lab.heads[i])
                (lab.client / f"member{i}").write_text(tip + "\n")
            count = []

            class Handler(Backend):
                def do_GET(self):
                    lab.refuse = False
                    if self.path.endswith("service=git-receive-pack"):
                        count.append(1)
                        if mode.isdigit():
                            lab.refuse = int((lab.client / "clock").read_text()) < int(
                                mode
                            )
                        if mode == "race" and len(count) == 1:
                            rival = lab.commit(
                                {**lab.initial, "extra": lab.blob("other")},
                                "other",
                                lab.base,
                            )
                            lab.git("push", str(lab.remote), rival + ":refs/heads/main")
                        lab.drop = mode == "ack"
                    self.serve()

            lab.server.RequestHandlerClass = Handler
            p = subprocess.run(
                ["bash", script, *map(str, range(lab.size))],
                cwd=lab.client,
                timeout=60,
                env=dict(
                    PATH=os.environ["PATH"],
                    HOME=str(lab.client),
                    GIT_CONFIG_NOSYSTEM="1",
                    GIT_CONFIG_GLOBAL=os.devnull,
                    GIT_ALLOW_PROTOCOL="http",
                    LC_ALL="C",
                ),
                check=True,
                capture_output=True,
                text=True,
            )
            result = tuple(map(int, p.stdout.split()))
            require(
                result[:2] == expected[:2] and len(count) == expected[1],
                (mode, result, p.stderr),
            )
            require(
                result[2] == expected[2] if mode != "race" else 1 <= result[2] <= 3,
                result,
            )
            require(lab.dropped == int(mode == "ack"), mode)
            require(
                lab.refusals == (expected[1] - expected[0] if mode.isdigit() else 0),
                mode,
            )
            if mode == "race":
                files["extra"] = lab.blob("other")
            require(
                lab.files("main", lab.remote)
                == (files if expected[0] else lab.initial),
                mode,
            )
            if mode == "300":
                # Counterfactual next turn: either wipe all receipts or preserve
                # only matching (head, dependency) pairs. No real Lean process.
                saved = [
                    (head, lab.initial[f"dep{i}"]) for i, head in enumerate(lab.heads)
                ]
                for changed in (False, True):
                    current = lab.files("main", lab.remote)
                    if changed:
                        current["dep0"] = lab.blob("0:1")
                    counts = []
                    for receipts in ([], saved):
                        count = 0
                        for i, head in enumerate(lab.heads):
                            dep = current[f"dep{i}"]
                            if (head, dep) not in receipts:
                                lab.check(i, dep)
                                count += 1
                        counts.append(count)
                    require(counts == [8, int(changed)], counts)
                    print("restart changed", changed, "cold vs retained", counts)
            print("batch loop", mode, "landed, attempts, virtual delay", result)


def main(tools):
    sources = {}
    for name, digest in DIGEST.items():
        raw = (tools / name).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest, name)
        sources[name] = raw.decode()

    def lines(name, first, last):
        return "\n".join(sources[name].splitlines()[first - 1 : last]) + "\n"

    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        probe_rest(sources["rest_merge.py"], folder)
        dispatch = (
            """
writer_clock_restore() { return 0; }
log_race_retry() { echo "race-$1"; }
log_throttle_retry() { :; }
retry_shared_group() { echo "$1"; }
finish_group() { echo "$1"; }
sleep() { echo "$1"; }
test_loop() {
  race_retries=0; throttle_retries=0; api_tries=0; OUT="$1"
  for TRY in {1..10}; do
"""
            + lines("git_merge.sh", 2401, 2432)
            + """
    esac
  done
}
test_loop "$1"
"""
        )
        for msg, expected in [
            ("fatal: returned error: 429", "10 20 30 DEFER"),
            ("[rejected] (fetch first)", "race-1 race-2 race-3 main-moved"),
            ("remote: protected branch", "DEFER"),
        ]:
            got = bash(dispatch, folder, msg).split()
            require(got == expected.split(), got)
            print("shared", msg, got)
        age = bash(
            lines("git_merge.sh", 1048, 1057)
            + lines("git_merge.sh", 1156, 1165)
            + lines("git_merge.sh", 1520, 1527)
            + """
Q=$PWD; mkdir req; FETCH_TIMEOUT=90; PUSH_TIMEOUT=150
date() { echo 1700000000; }
for gap in 0 280 600; do
    for extra in -1 0; do
        age=$((635-gap+extra))
        if request_can_wait "$((1700000000-age)).1.1"; then echo keep; else echo defer; fi
    done
done
""",
            folder,
        )
        require(age.split() == ["keep", "defer"] * 3, age)
        print("shared age + gap boundary 634/635 passed")
        keep = bash(
            """
merged=0; lost=0; lanes=0
for main_read in 0 1; do
    for BATCH_LAND_KEEP_OK in 0 1; do
        (
"""
            + lines("batch_pr.sh", 769, 772)
            + """
        ); echo $?
    done
done
""",
            folder,
        )
        require(keep.split() == ["0", "11", "0", "0"], keep)
        print("batch keep guard passed")
        wait = bash(
            """
sleep() { echo "$1"; }
out="error: 429"
for attempts in {1..20}; do
"""
            + lines("batch_pr.sh", 734, 738)
            + "done",
            folder,
        )
        require(list(map(int, wait.split())) == [10, 15, 20, 5] * 5, wait)
        print("batch push delay", sum(map(int, wait.split())))
        (folder / "err").write_text("HTTP 429")
        pauses = bash(
            lines("batch_lib.sh", 1325, 1344)
            + """
for i in {1..20}; do git_wait "$i" err 60 0 120; done
""",
            folder,
        )
        for i, w in enumerate(map(int, pauses.split())):
            require((60 <= w <= 90) if not i else (120 <= w <= 180), w)
        print("batch read delay ranges passed")
        for seconds in (60, 180, 300):
            (folder / "err").write_text(f"HTTP 429\nRetry-After: {seconds}\n")
            waits = bash(
                lines("batch_lib.sh", 1325, 1344)
                + """
for seed in {1..20}; do RANDOM=$seed; git_wait 1 err 60 0 120; done
""",
                folder,
            )
            values = list(map(int, waits.split()))
            require(
                len(values) == 20
                and min(values) >= seconds
                and max(values) <= seconds + 30,
                values,
            )
            print(
                "batch read visible Retry-After",
                seconds,
                "range",
                min(values),
                max(values),
            )
    probe_loop(lines)
    with laboratory(1) as lab:
        old = lab.commit(
            {**lab.initial, **lab.proofs}, "member", lab.base, lab.heads[0]
        )
        for path in ("unrelated", "dep0"):
            other = lab.commit(
                {**lab.initial, path: lab.blob("new")}, "rival", lab.base
            )
            result = bash(
                lines("batch_lib.sh", 3185, 3224)
                + """
catalogue_files() { :; }
prerequisite_of() { [[ $1 == proof0 ]] || return 1; echo dep0; }
WS=$PWD; BC=$PWD/slot; chainf=$PWD/paths; echo proof0 > "$chainf"
members=("1:$3")
if group_rebase "$1" "$2"; then echo "$tip"; else echo replan; fi
""",
                lab.client,
                lab.base,
                other,
                old,
            )
            if path == "dep0":
                require(result == "replan", result)
            else:
                require(
                    lab.git("rev-parse", result + "^1") == other
                    and lab.git("rev-parse", result + "^2") == lab.heads[0],
                    result,
                )
            print("group_rebase", path, result)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
