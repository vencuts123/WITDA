"""Cache bounded summaries only. Files on disk remain authoritative."""
from datetime import datetime
import json
import stat
from threading import RLock
from uuid import UUID
from app.services.paths import UNIFIED_REPORTS_DIR

_cache = {}
_lock = RLock()
_CATEGORIES = ("pc_health", "network", "windows_storage", "printer")
_LIMIT = 16 * 1024 * 1024


def _read(path, info=None):
    info = info or path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
        raise ValueError("Unsupported file")
    with path.open("rb") as stream:
        content = stream.read(info.st_size+1)
    if len(content)!=info.st_size:
        raise ValueError("File too large")
    data = json.loads(content.decode("utf-8-sig"))
    if (not isinstance(data, dict) or data.get("report_id") != str(UUID(path.stem))
            or data.get("category") not in _CATEGORIES or not isinstance(data.get("diagnostic_data"),dict)):
        raise ValueError("Invalid report")
    return data


def _summary(path):
    info = path.lstat()
    signature = (info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
    cached = _cache.get(path)
    if cached and signature == cached[0]:
        return cached[1:]
    report = _read(path, info)
    device = report.get("device")
    severity = str(report.get("overall_status")).lower()
    stamp = report["timestamp"]
    moment = datetime.fromisoformat(stamp).timestamp()
    entry = dict(report_id=report["report_id"], module=str(report.get("module") or "")[:150],
                 category=report["category"], timestamp=stamp, filename=path.name,
                 hostname=str(device.get("hostname") or "")[:255] if isinstance(device,dict) else "",
                 overall_status=severity if severity in ("normal","warning","critical") else "unknown",
                 findings_count=int(report.get("findings_count") or 0))
    if len(_cache) < 8192 or path in _cache:
        _cache[path] = (signature, moment, entry)
    return moment, entry


_ERRORS = (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError)


def list_reports(module=None, status=None, search=None, limit=50):
    UNIFIED_REPORTS_DIR.mkdir(parents=True,exist_ok=True)
    rows = []
    skipped = 0
    needle = (search or "").casefold()
    with _lock:
        paths = set(UNIFIED_REPORTS_DIR.glob("*.json"))
        for key in _cache.keys()-paths:
            del _cache[key]
        for path in paths:
            try:
                moment, entry = _summary(path)
            except _ERRORS:
                _cache.pop(path,None)
                skipped += 1
                continue
            if module and module != entry["category"]:
                continue
            if status and status != entry["overall_status"]:
                continue
            if needle and not any(needle in entry[k].casefold() for k in ("report_id","module","hostname")):
                continue
            rows.append((moment,entry))
    rows.sort(key=lambda pair:(pair[0],pair[1]["report_id"]),reverse=True)
    counts = dict(normal=0,warning=0,critical=0,unknown=0)
    modules = dict.fromkeys(_CATEGORIES,0)
    for _, item in rows:
        counts[item["overall_status"]] += 1
        modules[item["category"]] += 1
    return {"summary":{"counts":counts,"modules":modules},"total":len(rows),"skipped":skipped,
            "reports":[dict(entry) for _,entry in rows[:limit]]}


def get_report_by_id(report_id):
    try:
        key = str(UUID(str(report_id)))
        return _read(UNIFIED_REPORTS_DIR / (key+".json"))
    except _ERRORS:
        return None
