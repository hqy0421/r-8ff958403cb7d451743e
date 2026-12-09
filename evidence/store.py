import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from evidence.contract import Missing


SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    created TEXT NOT NULL,
    plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS samples (
    id TEXT PRIMARY KEY,
    experiment TEXT NOT NULL REFERENCES experiments(id),
    ordinal INTEGER NOT NULL,
    state TEXT NOT NULL,
    expires REAL NOT NULL,
    ticket TEXT NOT NULL,
    evidence TEXT,
    note TEXT,
    UNIQUE (experiment, ordinal)
);
CREATE INDEX IF NOT EXISTS samples_by_state ON samples(experiment, state);
CREATE TABLE IF NOT EXISTS deliveries (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    stamp TEXT NOT NULL,
    kind TEXT NOT NULL,
    build TEXT NOT NULL,
    experiment TEXT,
    details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS delivery_by_channel ON deliveries(channel, seq);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    experiment TEXT NOT NULL REFERENCES experiments(id),
    stamp TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS event_by_experiment ON events(experiment, seq);
"""


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class LaboratoryStore:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self.connect()
        try:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise ValueError("Unsupported experiment database revision")
            connection.executescript(SCHEMA)
            connection.execute("PRAGMA user_version = 1")
        finally:
            connection.close()

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=12, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def session(self, write=False):
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield Session(connection)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


class Session:
    def __init__(self, connection):
        self.db = connection

    def insert_plan(self, plan):
        self.db.execute(
            "INSERT INTO experiments(id, created, plan) VALUES (?, ?, ?)",
            (plan["id"], plan["created"], pack(plan)),
        )

    def plan(self, experiment):
        row = self.db.execute(
            "SELECT plan FROM experiments WHERE id = ?", (experiment,),
        ).fetchone()
        if row is None:
            raise Missing("Experiment not found")
        return json.loads(row["plan"])

    def plans(self):
        rows = self.db.execute(
            "SELECT plan FROM experiments ORDER BY created DESC, rowid DESC"
        )
        return [json.loads(row["plan"]) for row in rows]

    def add_ticket(self, ticket):
        self.db.execute(
            """INSERT INTO samples(id, experiment, ordinal, state, expires, ticket)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                ticket["id"], ticket["experiment"], ticket["ordinal"],
                ticket["status"], ticket["expires"], pack(ticket),
            ),
        )

    def decode_ticket(self, row):
        ticket = json.loads(row["ticket"])
        ticket["status"] = row["state"]
        ticket["payload"] = json.loads(row["evidence"]) if row["evidence"] else None
        ticket["note"] = row["note"]
        return ticket

    def ticket(self, sample):
        row = self.db.execute(
            "SELECT * FROM samples WHERE id = ?", (sample,),
        ).fetchone()
        if row is None:
            raise Missing("Collection ticket not found")
        return self.decode_ticket(row)

    def tickets(self, experiment):
        rows = self.db.execute(
            "SELECT * FROM samples WHERE experiment = ? ORDER BY ordinal", (experiment,),
        )
        return [self.decode_ticket(row) for row in rows]

    def settle(self, sample, state, payload=None, note=None):
        cursor = self.db.execute(
            """UPDATE samples SET state = ?, evidence = ?, note = ?
               WHERE id = ? AND state = 'leased'""",
            (state, pack(payload) if payload is not None else None, note, sample),
        )
        return cursor.rowcount == 1

    def event(self, experiment, stamp, action, detail):
        self.db.execute(
            "INSERT INTO events(experiment, stamp, action, detail) VALUES (?, ?, ?, ?)",
            (experiment, stamp, action, pack(detail)),
        )

    def events(self, experiment, after=0, limit=100):
        rows = self.db.execute(
            """SELECT seq, stamp, action, detail FROM events
               WHERE experiment = ? AND seq > ? ORDER BY seq LIMIT ?""",
            (experiment, after, limit),
        )
        return [
            {
                "seq": row["seq"], "stamp": row["stamp"],
                "action": row["action"], "detail": json.loads(row["detail"]),
            }
            for row in rows
        ]

    def add_delivery(self, channel, stamp, kind, build, experiment, details):
        cursor = self.db.execute(
            """INSERT INTO deliveries(channel, stamp, kind, build, experiment, details)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (channel, stamp, kind, build, experiment, pack(details)),
        )
        return cursor.lastrowid

    def deliveries(self, channel, limit=30):
        rows = self.db.execute(
            "SELECT * FROM deliveries WHERE channel = ? ORDER BY seq DESC LIMIT ?",
            (channel, limit),
        )
        result = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item["details"])
            result.append(item)
        return result
