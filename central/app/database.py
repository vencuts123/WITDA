import sqlite3
from contextlib import closing

SCHEMA = 1


def validate(db):
    row = db.execute(
        "SELECT schema_version, created_at FROM central_metadata WHERE id=1"
    ).fetchone()
    if not row or row[0] != SCHEMA or not row[1]:
        raise ValueError("Missing or unsupported Central database metadata.")


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS central_metadata (
            id INTEGER PRIMARY KEY CHECK (id=1),
            schema_version INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("""INSERT OR IGNORE INTO central_metadata
            (id, schema_version, created_at) VALUES (1, ?, CURRENT_TIMESTAMP)""", (SCHEMA,))
        validate(db)
        db.execute("""CREATE TABLE IF NOT EXISTS devices (
            device_id TEXT PRIMARY KEY,
            hostname TEXT NOT NULL,
            os_name TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            registered_at TEXT NOT NULL,
            last_seen TEXT NOT NULL
        )""")
        validate_devices(db)


def check(path):
    # A health probe must never create a replacement for a missing database.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        validate(db)
        validate_devices(db)


def validate_devices(db):
    db.execute("SELECT device_id, hostname, os_name, label, enabled, registered_at, last_seen FROM devices LIMIT 0")
