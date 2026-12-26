
import json
import uuid

from app.services import report_service


def sample_diagnostic():
    return {
        "diagnostic_id": "old-diagnostic-id",
        "timestamp": "2026-12-24T12:00:00+05:30",
        "findings": [
            {"name": "Printer issue", "severity": "high"}
        ],
        "overall_status": "critical",
        "limitations": ["Read-only diagnostic."],
        "printers": [{"Name": "Test Printer"}],
    }


def test_unified_report_structure():
    report = report_service.create_unified_report(
        "printer",
        sample_diagnostic(),
    )

    assert report["module"] == "Printer Diagnostics"
    assert report["category"] == "printer"
    assert report["overall_status"] == "critical"
    assert report["findings_count"] == 1
    assert report["source_diagnostic_id"] == "old-diagnostic-id"
    assert report["diagnostic_data"]["printers"][0]["Name"] == "Test Printer"
    assert uuid.UUID(report["report_id"])


def test_each_report_has_unique_id():
    first = report_service.create_unified_report(
        "network", {"findings": []}
    )

    second = report_service.create_unified_report(
        "network", {"findings": []}
    )

    assert first["report_id"] != second["report_id"]


def test_unsupported_module_is_rejected():
    try:
        report_service.create_unified_report(
            "unsupported", {}
        )
        assert False, "Expected ValueError"

    except ValueError:
        pass


def test_invalid_findings_are_normalized():
    report = report_service.create_unified_report(
        "pc-health",
        {"findings": "invalid"},
    )

    assert report["findings"] == []
    assert report["findings_count"] == 0


def test_save_unified_report(monkeypatch, tmp_path):
    monkeypatch.setattr(
        report_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    report = report_service.create_unified_report(
        "printer",
        sample_diagnostic(),
    )

    saved = report_service.save_unified_report(report)

    report_path = tmp_path / saved["filename"]

    assert report_path.exists()

    with report_path.open("r", encoding="utf-8") as file:
        stored = json.load(file)

    assert stored["report_id"] == report["report_id"]
    assert stored["module"] == "Printer Diagnostics"
