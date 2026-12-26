

import json
import uuid

from app.services import history_service


def create_report(
    tmp_path,
    module="Printer Diagnostics",
    category="printer",
    status="critical",
    hostname="TEST-PC",
):
    report_id = str(uuid.uuid4())

    report = {
        "report_id": report_id,
        "module": module,
        "category": category,
        "device": {"hostname": hostname},
        "timestamp": "2026-12-24T12:00:00+05:30",
        "overall_status": status,
        "findings_count": 1,
        "findings": [],
        "diagnostic_data": {},
        "limitations": [],
    }

    path = tmp_path / f"{report_id}.json"

    with path.open("w", encoding="utf-8") as file:
        json.dump(report, file)

    return report


def test_list_reports(monkeypatch, tmp_path):
    create_report(tmp_path)

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.list_reports()

    assert result["total"] == 1
    assert len(result["reports"]) == 1


def test_filter_reports_by_module(monkeypatch, tmp_path):
    create_report(tmp_path, category="printer")
    create_report(
        tmp_path,
        module="Network Diagnostics",
        category="network",
        status="normal",
    )

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.list_reports(module="network")

    assert result["total"] == 1
    assert result["reports"][0]["category"] == "network"


def test_filter_reports_by_status(monkeypatch, tmp_path):
    create_report(tmp_path, status="critical")
    create_report(tmp_path, status="normal")

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.list_reports(status="critical")

    assert result["total"] == 1
    assert result["reports"][0]["overall_status"] == "critical"


def test_search_reports_by_hostname(monkeypatch, tmp_path):
    create_report(tmp_path, hostname="OFFICE-PC")
    create_report(tmp_path, hostname="HOME-PC")

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.list_reports(search="office")

    assert result["total"] == 1
    assert result["reports"][0]["hostname"] == "OFFICE-PC"


def test_get_report_by_id(monkeypatch, tmp_path):
    report = create_report(tmp_path)

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.get_report_by_id(
        report["report_id"]
    )

    assert result["report_id"] == report["report_id"]


def test_invalid_report_id_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    assert history_service.get_report_by_id("../invalid") is None


def test_missing_report_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    assert history_service.get_report_by_id(
        str(uuid.uuid4())
    ) is None


def test_limit_is_applied(monkeypatch, tmp_path):
    create_report(tmp_path)
    create_report(tmp_path)

    monkeypatch.setattr(
        history_service,
        "UNIFIED_REPORTS_DIR",
        tmp_path,
    )

    result = history_service.list_reports(limit=1)

    assert result["total"] == 2
    assert len(result["reports"]) == 1
