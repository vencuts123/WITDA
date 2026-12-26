import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

router = APIRouter(prefix="/api/devices", tags=["Devices"])


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device_id: UUID
    hostname: str = Field(min_length=1, max_length=255)
    os_name: str = Field(min_length=1, max_length=160)


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str | None = Field(default=None, max_length=100)
    enabled: StrictBool | None = None


@contextmanager
def connection(request, write=False):
    uri = request.app.state.database.as_uri() + ("?mode=rw" if write else "?mode=ro")
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    except sqlite3.Error as exc:
        raise HTTPException(503, "Device database unavailable.") from exc


def output(row):
    return dict(dict(row), enabled=bool(row["enabled"]))


def lookup(db, key):
    row = db.execute("SELECT * FROM devices WHERE device_id=?", (str(key),)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown device.")
    return output(row)


def now():
    return datetime.now(timezone.utc).isoformat()


@router.post("/register")
def register(request: Request, data: Registration):
    """Register or check in again using the same persistent installation ID."""
    with connection(request, True) as db:
        stamp = now()
        db.execute("""INSERT INTO devices(device_id, hostname, os_name, registered_at, last_seen)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT(device_id) DO UPDATE SET
            hostname=excluded.hostname, os_name=excluded.os_name, last_seen=excluded.last_seen
            WHERE devices.enabled=1""", (str(data.device_id), data.hostname, data.os_name, stamp, stamp))
        device = lookup(db, data.device_id)
        if not device["enabled"]:
            raise HTTPException(403, "Device disabled.")
        return device


@router.get("")
def devices(request: Request, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    with connection(request) as db:
        total = db.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        rows = db.execute("SELECT * FROM devices ORDER BY last_seen DESC, device_id LIMIT ? OFFSET ?",
                          (limit, offset))
        return {"total": total, "devices": [output(row) for row in rows]}


@router.get("/{device_id}")
def detail(request: Request, device_id: UUID):
    with connection(request) as db:
        return lookup(db, device_id)


@router.patch("/{device_id}")
def edit(request: Request, device_id: UUID, changes: Changes):
    if changes.enabled is None and changes.label is None:
        raise HTTPException(422, "Supply label or enabled.")
    with connection(request, True) as db:
        db.execute("""UPDATE devices SET label=COALESCE(?, label), enabled=COALESCE(?, enabled)
                      WHERE device_id=?""", (changes.label, changes.enabled, str(device_id)))
        return lookup(db, device_id)


@router.post("/{device_id}/heartbeat")
def heartbeat(request: Request, device_id: UUID):
    with connection(request, True) as db:
        if not lookup(db, device_id)["enabled"]:
            raise HTTPException(403, "Device disabled.")
        db.execute("UPDATE devices SET last_seen=? WHERE device_id=?", (now(), str(device_id)))
        return lookup(db, device_id)
