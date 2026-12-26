from app.diagnostics.printer import (
    decode_printer_status,
    determine_printer_status,
    generate_printer_findings,
    normalize_list,
    run_printer_diagnostic,
)

def test_normalize_list():
    assert normalize_list(None) == []
    assert normalize_list({"Name": "Printer"}) == [{"Name": "Printer"}]
    assert normalize_list([{"Name": "Printer"}]) == [{"Name": "Printer"}]

def test_decode_normal_printer_status():
    assert decode_printer_status(0) == ["normal"]

def test_decode_error_and_pending_deletion():
    result = decode_printer_status(6)

    assert "error" in result
    assert "pending_deletion" in result

def test_critical_status_when_high_finding_exists():
    findings = [{"severity": "high"}]

    assert determine_printer_status(findings) == "critical"

def test_warning_status_when_medium_finding_exists():
    findings = [{"severity": "medium"}]

    assert determine_printer_status(findings) == "warning"

def test_normal_status_without_findings():
    assert determine_printer_status([]) == "normal"

def test_detects_printer_error():
    findings = generate_printer_findings(
        printers=[
            {
                "Name": "HP LaserJet M1005",
                "PrinterStatus": 6,
                "DriverName": "HP LaserJet M1005",
                "PortName": "USB001",
            }
        ],
        printer_details=[],
        drivers=[{"Name": "HP LaserJet M1005"}],
        ports=[{"Name": "USB001"}],
        spooler=[{"State": "Running"}],
        jobs=[],
    )

    assert any(
        finding["id"] == "printer_status_HP LaserJet M1005"
        for finding in findings
    )

def test_detects_spooler_not_running():
    findings = generate_printer_findings(
        printers=[],
        printer_details=[],
        drivers=[],
        ports=[],
        spooler=[{"State": "Stopped"}],
        jobs=[],
    )

    assert any(
        finding["id"] == "spooler_not_running"
        for finding in findings
    )

def test_detects_missing_printer_port():
    findings = generate_printer_findings(
        printers=[
            {
                "Name": "Test Printer",
                "PrinterStatus": 0,
                "DriverName": "Test Driver",
                "PortName": "USB999",
            }
        ],
        printer_details=[],
        drivers=[{"Name": "Test Driver"}],
        ports=[{"Name": "USB001"}],
        spooler=[{"State": "Running"}],
        jobs=[],
    )

    assert any(
        finding["id"] == "printer_port_missing_Test Printer"
        for finding in findings
    )

def test_printer_diagnostic_structure(monkeypatch):
    available = {
        "available": True,
        "data": [],
        "error": None,
    }

    monkeypatch.setattr(
        "app.diagnostics.printer.get_printer_inventory",
        lambda: {
            "available": True,
            "data": [
                {
                    "Name": "Microsoft Print to PDF",
                    "PrinterStatus": 0,
                    "DriverName": "Microsoft Print To PDF",
                    "PortName": "PORTPROMPT:",
                }
            ],
            "error": None,
        },
    )

    monkeypatch.setattr(
        "app.diagnostics.printer.get_windows_printer_details",
        lambda: {
            "available": True,
            "data": [
                {
                    "Name": "Microsoft Print to PDF",
                    "Default": True,
                    "WorkOffline": False,
                }
            ],
            "error": None,
        },
    )

    monkeypatch.setattr(
        "app.diagnostics.printer.get_printer_drivers",
        lambda: {
            "available": True,
            "data": [{"Name": "Microsoft Print To PDF"}],
            "error": None,
        },
    )

    monkeypatch.setattr(
        "app.diagnostics.printer.get_printer_ports",
        lambda: {
            "available": True,
            "data": [{"Name": "PORTPROMPT:"}],
            "error": None,
        },
    )

    monkeypatch.setattr(
        "app.diagnostics.printer.get_print_spooler_status",
        lambda: {
            "available": True,
            "data": [{"State": "Running"}],
            "error": None,
        },
    )

    monkeypatch.setattr(
        "app.diagnostics.printer.get_print_jobs",
        lambda: available,
    )

    result = run_printer_diagnostic()

    assert result["module"] == "Printer Diagnostics"
    assert result["summary"]["printer_count"] == 1
    assert result["summary"]["default_printer"] == "Microsoft Print to PDF"
    assert result["overall_status"] == "normal"
    assert isinstance(result["findings"], list)
    assert "limitations" in result