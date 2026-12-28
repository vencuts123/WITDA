import json
import os
import platform
import socket
import sqlite3
import logging
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4
from fastapi import Request, HTTPException
from app.api.devices import register, Registration, connection, output


def source():
    return Path(os.getenv("WITDA_LOCAL_REPORTS", r"E:\WITDA\reports\unified"))


def prepare(path):
    # Import one prior database once, leaving the previous installation untouched.
    if path.exists() or os.getenv("WITDA_CENTRAL_DATA_DIR"):
        return
    for base in (Path(r"E:\WITDA-Central-M82"), Path(r"E:\WITDA-Central")):
        old = base / "data" / path.name
        if not old.is_file():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".import")
        with closing(sqlite3.connect(old.resolve().as_uri()+"?mode=ro", uri=True)) as src, closing(sqlite3.connect(tmp)) as dest:
            src.backup(dest)
        identity = old.with_name("local_device_id.txt")
        target = path.with_name(identity.name)
        if identity.exists() and not target.exists():
            target.write_text(str(UUID(identity.read_text().strip())), encoding="ascii")
        tmp.replace(path)
        print("Imported a copy of", old)
        break


def configure(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
          report_id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(device_id),
          category TEXT NOT NULL, severity TEXT NOT NULL, recorded TEXT NOT NULL,
          findings INTEGER NOT NULL, payload TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS report_status ON reports(severity)")
        db.execute("CREATE INDEX IF NOT EXISTS recent_reports ON reports(recorded DESC)")


def identify(path):
    file = path.with_name("local_device_id.txt")
    if not file.exists():
        with file.open("x", encoding="ascii") as stream:
            stream.write(str(uuid4()))
    return Registration(device_id=UUID(file.read_text().strip()), hostname=socket.gethostname(),
                        os_name=platform.system()+" "+platform.release())


def parse(file, key):
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 16*1024*1024:
        raise ValueError("Report too large")
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    rid = str(UUID(str(data["report_id"])))
    if rid != file.stem:
        raise ValueError("Report ID mismatch")
    kind = data["category"]
    if kind not in ("pc_health","windows_storage","printer","network") or not isinstance(data["diagnostic_data"],dict):
        raise ValueError("Unsupported report")
    stamp = datetime.fromisoformat(data["timestamp"]).astimezone(timezone.utc).isoformat()
    severity = str(data.get("overall_status")).lower()
    if severity not in ("normal","warning","critical"):
        severity = "unknown"
    findings = data.get("findings", [])
    count = len(findings) if isinstance(findings,list) else 0
    return rid,key,kind,severity,stamp,count,json.dumps(data,allow_nan=False)


def sync_once(app, folder, identity):
    req = SimpleNamespace(app=app)
    key = str(identity.device_id)
    register(req, identity)
    if not folder.is_dir():
        return "Waiting for the Local report folder"
    with connection(req) as db:
        known = {row[0] for row in db.execute("SELECT report_id FROM reports")}
    def save_batch(batch):
        with connection(req, True) as db:
            if not db.execute("SELECT enabled FROM devices WHERE device_id=?", (key,)).fetchone()[0]:
                raise HTTPException(403, "Device disabled")
            db.executemany("INSERT INTO reports VALUES(?,?,?,?,?,?,?) ON CONFLICT(report_id) DO NOTHING",batch)
    batch = []
    batch_size = 0
    skipped = 0
    for file in folder.glob("*.json"):
        if file.stem in known:
            continue
        try:
            record = parse(file, key)
        except (ValueError,KeyError,TypeError,OSError,OverflowError,RecursionError):
            skipped += 1
            continue
        batch.append(record)
        batch_size += len(record[-1])
        if len(batch) >= 50 or batch_size >= 4*1024*1024:
            save_batch(batch)
            batch.clear()
            batch_size = 0
    if batch:
        save_batch(batch)
    return f"Sync active • {skipped} unreadable or unsupported" if skipped else "Sync active"


def work(app, stop):
    while not stop.is_set():
        try:
            identity = identify(app.state.database)
            app.state.current = str(identity.device_id)
            status = sync_once(app, source(), identity)
        except HTTPException as exc:
            status = "Paused • device disabled" if exc.status_code == 403 else exc.detail
        except Exception:
            logging.exception("Local sync failed")
            status = "Sync failed • see terminal"
        app.state.sync = status
        app.state.checked = datetime.now(timezone.utc).isoformat()
        stop.wait(10)


def dashboard_data(request: Request, page: int = 1):
    state = request.app.state
    with connection(request) as db:
        counts = dict(db.execute("SELECT severity, count(*) FROM reports GROUP BY severity"))
        rows = db.execute("""SELECT r.report_id,r.recorded,r.category,r.severity,r.findings,d.hostname
            FROM reports r JOIN devices d USING(device_id)
            ORDER BY recorded DESC,report_id LIMIT 25 OFFSET ?""", (min(1000000,max(0,page-1))*25,))
        return dict(counts=counts, reports=[dict(row) for row in rows],
                    devices=[output(row) for row in db.execute("SELECT * FROM devices ORDER BY last_seen DESC")],
                    sync=getattr(state,"sync","Starting"),checked=getattr(state,"checked",None),
                    current=getattr(state,"current",None),folder=str(source()))


def report_detail(request: Request, report_id: UUID):
    with connection(request) as db:
        row = db.execute("SELECT payload FROM reports WHERE report_id=?", (str(report_id),)).fetchone()
        if not row:
            raise HTTPException(404,"Report unavailable")
        return json.loads(row[0])
