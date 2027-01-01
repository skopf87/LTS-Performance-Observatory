"""Measure only trusted, generated Lean fixtures. No PR content is executed."""

import csv, subprocess, tempfile, time, sys
from pathlib import Path
from dataclasses import replace
from contextlib import closing
from .checked_resume import Review, Receipts, Turn


def bench():
    version = subprocess.check_output(["lean", "--version"], text=True).strip()
    if not version.startswith("Lean (version 4.33.1,"):
        raise RuntimeError(version)
    print(version, file=sys.stderr)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "Lab.lean"

        def check(r):
            path.write_text("def dep : Nat := " + r.dependencies[0][1] + "\n" + r.proof)
            return (
                subprocess.run(
                    ["lean", str(path)], cwd=d, timeout=30, check=True
                ).returncode
                == 0
            )

        group = [
            Review(
                i,
                f"head{i}",
                f"theorem result{i} : dep + {i} = {i} + dep := Nat.add_comm _ _\n",
                (("dep", "1"),),
                "catalogue",
                "open",
                "v1",
                version,
            )
            for i in range(1, 9)
        ]
        for repeat in range(3):
            saved = Path(d) / f"saved{repeat}"
            store = Receipts(saved)
            with closing(store.db):
                for r in group:
                    store.validate(r, 0, check)
            for changed in (0, 1, 8):
                updated = [
                    replace(r, dependencies=(("dep", "2"),)) if i < changed else r
                    for i, r in enumerate(group)
                ]
                turn = Turn(0, 600).defer(0, "push429", retry_after=300)
                if turn.decision(299) != "release":
                    raise RuntimeError("early retry")
                for mode in (
                    ("cold", "resume") if repeat % 2 == 0 else ("resume", "cold")
                ):
                    start = time.perf_counter()
                    store = Receipts(":memory:")
                    with closing(store.db):
                        if mode == "resume":
                            with closing(Receipts(saved).db) as source:
                                source.backup(store.db)
                        checks = sum(
                            store.validate(r, 300, check) == "checked" for r in updated
                        )
                        if checks != (8 if mode == "cold" else changed):
                            raise RuntimeError("invalid reuse")
                        if (
                            turn.decision(
                                300, current=True, reserved=True, inputs_valid=True
                            )
                            != "prepare on fresh main"
                        ):
                            raise RuntimeError("resume failed")
                    yield (
                        repeat,
                        changed,
                        mode,
                        checks,
                        round(time.perf_counter() - start, 6),
                    )


if __name__ == "__main__":
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["repeat", "changed", "mode", "lean_calls", "seconds"])
    out.writerows(bench())
