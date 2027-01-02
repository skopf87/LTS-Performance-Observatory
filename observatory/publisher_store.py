"""Durable checked-batch queue: many checker processes, one fenced publisher.

Times are caller-supplied seconds, so a trace replay can drive the same store.
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = (
    """CREATE TABLE batch(id INTEGER PRIMARY KEY AUTOINCREMENT, pr INTEGER NOT NULL,
    head TEXT NOT NULL, proof_path TEXT NOT NULL, proof_blob TEXT NOT NULL,
    dep_path TEXT NOT NULL, dep_blob TEXT NOT NULL, checker TEXT NOT NULL,
    checked_at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'ready'
    CHECK(state IN ('ready','attempted','published','recheck')),
    attempt_id INTEGER, published_tip TEXT, published_at REAL, UNIQUE(pr, head))""",
    """CREATE TABLE attempt(id INTEGER PRIMARY KEY AUTOINCREMENT, epoch INTEGER NOT NULL,
    base TEXT NOT NULL, tip TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'planned'
    CHECK(state IN ('planned','landed','refused','unknown','superseded')),
    created_at REAL NOT NULL)""",
    """CREATE TABLE lease(one INTEGER PRIMARY KEY CHECK(one=1), epoch INTEGER NOT NULL,
    owner TEXT NOT NULL, expires_at REAL NOT NULL)""",
    "INSERT INTO lease VALUES(1, 0, '', 0)",
    "CREATE INDEX batch_state ON batch(state, id)",
)


class Fenced(RuntimeError):
    """The caller's lease epoch is no longer current."""


class Corrupt(RuntimeError):
    """The queue is missing or damaged. Never replace it with an empty one."""


class Store:
    def __init__(self, path, *, create=False, verify=True, busy_s=10.0):
        path = Path(path).resolve()
        if create:
            # Exclusive creation: an existing (even damaged) file is never reused.
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        elif not path.is_file() or path.stat().st_size < 100:
            # SQLite treats a zero-length file as a valid empty database.
            raise Corrupt(f"queue missing or truncated: {path}")
        try:
            self.db = sqlite3.connect(
                path.as_uri() + "?mode=rw",
                uri=True,
                timeout=busy_s,
                isolation_level=None,
            )
            self.db.row_factory = sqlite3.Row
            if create:
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            if create:
                with self.tx():
                    for statement in SCHEMA:
                        self.db.execute(statement)
            elif verify:
                check = [r[0] for r in self.db.execute("PRAGMA quick_check")]
                tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master")}
                if check != ["ok"] or not {"batch", "attempt", "lease"} <= tables:
                    raise Corrupt(f"queue failed verification: {check[:3]}")
                if self.db.execute("SELECT count(*) FROM lease").fetchone()[0] != 1:
                    raise Corrupt("lease row missing")
        except sqlite3.DatabaseError as error:
            if "locked" in str(error):
                raise
            raise Corrupt(str(error)) from error

    def close(self):
        self.db.close()

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    @contextmanager
    def fenced(self, epoch):
        with self.tx() as db:
            current = db.execute("SELECT epoch FROM lease").fetchone()[0]
            if epoch != current:
                raise Fenced(f"epoch {epoch} superseded by {current}")
            yield db

    # Checker side

    def submit(
        self, pr, head, proof_path, proof_blob, dep_path, dep_blob, checker,
        checked_at, *, before_commit=None,
    ):
        """Idempotent on (pr, head). Returns True only for newly accepted work."""
        with self.tx() as db:
            new = db.execute(
                "INSERT INTO batch(pr,head,proof_path,proof_blob,dep_path,dep_blob,"
                "checker,checked_at) VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(pr,head) DO NOTHING",
                (pr, head, proof_path, proof_blob, dep_path, dep_blob, checker, checked_at),
            ).rowcount
            if before_commit:
                before_commit()
        return bool(new)

    # Publisher side

    def acquire(self, owner, now, ttl):
        """New epoch if the lease expired or is already ours, else None."""
        with self.tx() as db:
            lease = db.execute("SELECT * FROM lease").fetchone()
            if lease["owner"] != owner and lease["expires_at"] > now:
                return None
            epoch = lease["epoch"] + 1
            db.execute(
                "UPDATE lease SET epoch=?,owner=?,expires_at=?", (epoch, owner, now + ttl)
            )
        return epoch

    def renew(self, epoch, now, ttl):
        with self.fenced(epoch) as db:
            db.execute("UPDATE lease SET expires_at=?", (now + ttl,))

    def batches(self, state=None):
        where, args = (" WHERE state=?", (state,)) if state else ("", ())
        return self.db.execute(f"SELECT * FROM batch{where} ORDER BY id", args).fetchall()

    def ready(self, limit, now):
        """Oldest first. A head followed by a newer one of the same pull request is never offered."""
        return self.db.execute(
            "SELECT * FROM batch WHERE state='ready' AND checked_at<=? AND NOT EXISTS"
            " (SELECT 1 FROM batch n WHERE n.pr=batch.pr AND n.id>batch.id) ORDER BY id LIMIT ?",
            (now, limit),
        ).fetchall()

    def begin_attempt(self, epoch, base, tip, batch_ids, now):
        """Record intent, atomically, BEFORE anything is pushed."""
        with self.fenced(epoch) as db:
            attempt = db.execute(
                "INSERT INTO attempt(epoch,base,tip,created_at) VALUES(?,?,?,?)",
                (epoch, base, tip, now),
            ).lastrowid
            for batch in batch_ids:
                changed = db.execute(
                    "UPDATE batch SET state='attempted',attempt_id=? "
                    "WHERE id=? AND state='ready'",
                    (attempt, batch),
                ).rowcount
                if changed != 1:
                    raise ValueError(f"batch {batch} is not ready")
        return attempt

    def mark_unknown(self, epoch, attempt_id):
        with self.fenced(epoch) as db:
            db.execute(
                "UPDATE attempt SET state='unknown' WHERE id=? AND state='planned'",
                (attempt_id,),
            )

    def unresolved(self, epoch):
        with self.fenced(epoch) as db:
            return db.execute(
                "SELECT * FROM attempt WHERE state IN ('planned','unknown') ORDER BY id"
            ).fetchall()

    def resolve(self, epoch, attempt_id, landed, now):
        with self.fenced(epoch) as db:
            attempt = db.execute(
                "SELECT * FROM attempt WHERE id=? AND state IN ('planned','unknown')",
                (attempt_id,),
            ).fetchone()
            if attempt is None:
                raise ValueError(f"attempt {attempt_id} is not unresolved")
            state = (
                "landed" if landed
                else "refused" if attempt["epoch"] == epoch
                else "superseded"
            )
            db.execute("UPDATE attempt SET state=? WHERE id=?", (state, attempt_id))
            if landed:
                db.execute(
                    "UPDATE batch SET state='published',published_tip=?,published_at=? "
                    "WHERE attempt_id=? AND state='attempted'",
                    (attempt["tip"], now, attempt_id),
                )
            else:
                db.execute(
                    "UPDATE batch SET state='ready' WHERE attempt_id=? AND state='attempted'",
                    (attempt_id,),
                )

    def adopt(self, epoch, batch_id, tip, now):
        """A ready batch whose head is already on main: a late push delivered it."""
        with self.fenced(epoch) as db:
            db.execute(
                "UPDATE batch SET state='published',published_tip=?,published_at=? "
                "WHERE id=? AND state IN ('ready','recheck')",
                (tip, now, batch_id),
            )

    def mark_recheck(self, epoch, batch_id):
        with self.fenced(epoch) as db:
            db.execute(
                "UPDATE batch SET state='recheck' WHERE id=? AND state='ready'", (batch_id,)
            )

    def complete_recheck(self, epoch, batch_id, dep_blob, now):
        with self.fenced(epoch) as db:
            db.execute(
                "UPDATE batch SET state='ready',dep_blob=?,checked_at=? "
                "WHERE id=? AND state='recheck'",
                (dep_blob, now, batch_id),
            )

    def counts(self):
        counts = dict.fromkeys(("ready", "attempted", "published", "recheck"), 0)
        counts.update(
            self.db.execute("SELECT state,count(*) FROM batch GROUP BY state").fetchall()
        )
        return counts
