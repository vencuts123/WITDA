

import json
import uuid

from datetime import datetime, timezone
from pathlib import Path

from app.services.device_service import get_device_information


from app.services.paths import UNIFIED_REPORTS_DIR

MODULES = {
    "pc-health": {
        "module": "PC Health",
        "category": "pc_health",
    },
    "network": {
        "module": "Network Diagnostics",
        "category": "network",
    },
    "windows-storage": {
        "module": "Windows & Storage",
        "category": "windows_storage",
    },
    "printer": {
        "module": "Printer Diagnostics",
        "category": "printer",
    },
}


def create_unified_report(
    module_key: str,
    diagnostic_data: dict,
    device_info: dict | None = None,
) -> dict:
    """Convert an existing diagnostic result into a unified report."""

    if module_key not in MODULES:
        raise ValueError("Unsupported diagnostic module.")

    if not isinstance(diagnostic_data, dict):
        raise ValueError("Diagnostic data must be a dictionary.")

    module_info = MODULES[module_key]

    findings = diagnostic_data.get("findings", [])

    if not isinstance(findings, list):
        findings = []

    source_timestamp = diagnostic_data.get("timestamp")

    timestamp = (
        source_timestamp
        if isinstance(source_timestamp, str) and source_timestamp
        else datetime.now(timezone.utc).isoformat()
    )

    report = {
        "report_id": str(uuid.uuid4()),
        "module": module_info["module"],
        "category": module_info["category"],
        "device": device_info or get_device_information(),
        "timestamp": timestamp,
        "overall_status": diagnostic_data.get(
            "overall_status", "unknown"
        ),
        "findings_count": len(findings),
        "findings": findings,
        "source_diagnostic_id": diagnostic_data.get(
            "diagnostic_id"
        ),
        "diagnostic_data": diagnostic_data,
        "limitations": diagnostic_data.get("limitations", []),
    }

    return report


def save_unified_report(report: dict) -> dict:
    """Save a unified report as a JSON file."""

    report_id = report.get("report_id")

    if not report_id:
        raise ValueError("Report ID is missing.")

    UNIFIED_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = UNIFIED_REPORTS_DIR / f"{report_id}.json"

    # Prevent accidental overwrite of an existing report.
    if report_path.exists():
        raise FileExistsError("Report already exists.")

    temporary_path = report_path.with_suffix(".tmp")

    try:
        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(
                report,
                file,
                indent=4,
                ensure_ascii=False,
            )

        temporary_path.replace(report_path)

    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    return {
        "filename": report_path.name,
        "report_path": str(report_path),
        "report_id": report_id,
    }


def generate_and_save_report(
    module_key: str,
    diagnostic_data: dict,
) -> dict:
    """Create and persist a unified diagnostic report."""

    report = create_unified_report(
        module_key=module_key,
        diagnostic_data=diagnostic_data,
    )

    saved = save_unified_report(report)
    try:
        from app.report_pdf import save_pdf
        save_pdf(report, UNIFIED_REPORTS_DIR.parent / "pdf")
        pdf_saved = True
    except Exception:
        import logging
        logging.getLogger(__name__).exception("PDF unavailable for %s", saved["report_id"])
        pdf_saved = False

    return {
        "message": "Unified report saved successfully.",
        "pdf_saved": pdf_saved,
        "filename": saved["filename"],
        "report_id": saved["report_id"],
        "report": report,
    }
