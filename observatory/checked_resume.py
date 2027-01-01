"""Offline prototype. The trusted checker supplies the complete input closure."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Review:
    pr: int
    head: str
    proof: str
    dependencies: tuple
    catalogue: str
    flags: str
    policy: str
    toolchain: str

    def key(self):
        def valid(s):
            return isinstance(s, str) and bool(s.strip())

        if (
            type(self.pr) != int
            or self.pr <= 0
            or not all(
                valid(x)
                for x in (
                    self.head,
                    self.proof,
                    self.catalogue,
                    self.flags,
                    self.policy,
                    self.toolchain,
                )
            )
        ):
            raise ValueError("incomplete review")
        if not self.dependencies or any(
            not valid(k) or not valid(v) for k, v in self.dependencies
        ):
            raise ValueError("missing closure")
        if len(dict(self.dependencies)) != len(self.dependencies):
            raise ValueError("duplicate dependency")
        raw = json.dumps(
            {**asdict(self), "dependencies": sorted(self.dependencies)}, sort_keys=True
        )
        return hashlib.sha256(raw.encode()).hexdigest()


class Receipts:
    """Only for a private, trusted local store, never supplied by a PR."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS passed (pr INTEGER PRIMARY KEY, digest TEXT, checked INTEGER)"
        )

    def validate(self, review, now, check, ttl=600):
        digest = review.key()
        row = self.db.execute(
            "SELECT digest,checked FROM passed WHERE pr=?", (review.pr,)
        ).fetchone()
        if row and row[0] == digest and 0 <= now - row[1] < ttl:
            return "reused"
        with self.db:
            self.db.execute("DELETE FROM passed WHERE pr=?", (review.pr,))
        if check(review) is not True:
            raise ValueError("check failed")
        with self.db:
            self.db.execute(
                "INSERT INTO passed VALUES (?,?,?)", (review.pr, digest, now)
            )
        return "checked"


@dataclass(frozen=True)
class Turn:
    ready: int
    deadline: int
    attempted_tip: str = ""
    reads: int = 0
    writes: int = 0

    def defer(self, now, event, retry_after=0, tip=""):
        if event not in ("fetch429", "push429", "unknown", "race") or retry_after < 0:
            raise ValueError("manual review")
        if self.attempted_tip or now < self.ready or now >= self.deadline:
            raise ValueError("unresolved or outside turn")
        if event == "unknown" and not tip:
            raise ValueError("missing attempted tip")
        reads = self.reads + 1 if event == "fetch429" else 0
        writes = self.writes + int(event == "push429")
        delay = {
            "fetch429": min(180, 60 * reads),
            "push429": min(120, 10 * writes),
            "unknown": 5,
            "race": 1,
        }[event]
        return Turn(
            now + max(delay, retry_after),
            self.deadline,
            tip if event == "unknown" else "",
            reads,
            writes,
        )

    def decision(
        self,
        now,
        *,
        tip_in_main=None,
        current=False,
        reserved=False,
        inputs_valid=False,
    ):
        if now < self.ready:
            return "release"
        if self.attempted_tip:
            if tip_in_main is True:
                return "already landed"
            if tip_in_main is not False:
                return "reconcile"
        if now >= self.deadline:
            return "expired"
        if not all(x is True for x in (current, reserved, inputs_valid)):
            return "hold"
        return "prepare on fresh main"
