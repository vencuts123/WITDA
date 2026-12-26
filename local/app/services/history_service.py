
import json
import uuid

from app.services.paths import UNIFIED_REPORTS_DIR


def list_reports(
    module: str | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = 50,
):
    """Return report summaries with optional filters."""

    UNIFIED_REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    reports = []

    for report_path in UNIFIED_REPORTS_DIR.glob("*.json"):
        try:
            with report_path.open("r", encoding="utf-8") as file:
                report = json.load(file)

            if not isinstance(report, dict):
                continue

            device = report.get("device", {})

            if not isinstance(device, dict):
                device = {}

            if module and report.get("category") != module:
                continue

            if status and report.get("overall_status") != status:
                continue

            if search:
                search_text = search.casefold()

                searchable_values = [
                    str(report.get("report_id", "")),
                    str(report.get("module", "")),
                    str(device.get("hostname", "")),
                ]

                if not any(
                    search_text in value.casefold()
                    for value in searchable_values
                ):
                    continue

            reports.append({
                "report_id": report.get("report_id"),
                "module": report.get("module"),
                "category": report.get("category"),
                "hostname": device.get("hostname"),
                "timestamp": report.get("timestamp"),
                "overall_status": report.get("overall_status"),
                "findings_count": report.get("findings_count", 0),
                "filename": report_path.name,
            })

        except (OSError, UnicodeError, json.JSONDecodeError):
            # Ignore unreadable or incomplete report files.
            continue

    reports.sort(
        key=lambda item: str(item.get("timestamp") or ""),
        reverse=True,
    )

    counts = dict(normal=0, warning=0, critical=0, unknown=0)
    modules = dict(pc_health=0, network=0, windows_storage=0, printer=0)
    for entry in reports:
        severity = str(entry["overall_status"]).lower()
        counts[severity if severity in counts else "unknown"] += 1
        category = str(entry["category"])
        if category in modules:
            modules[category] += 1

    return {
        "summary": {"counts": counts, "modules": modules},
        "total": len(reports),
        "reports": reports[:limit],
    }


def get_report_by_id(report_id: str):
    """Retrieve a report using its UUID."""

    try:
        validated_id = str(uuid.UUID(report_id))
    except (ValueError, TypeError, AttributeError):
        return None

    report_path = UNIFIED_REPORTS_DIR / f"{validated_id}.json"

    if not report_path.is_file():
        return None

    try:
        with report_path.open("r", encoding="utf-8") as file:
            report = json.load(file)

        if not isinstance(report, dict):
            return None

        if report.get("report_id") != validated_id:
            return None

        return report

    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
