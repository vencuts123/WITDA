from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
from app.services.process_utils import no_console_window_options
from datetime import datetime, timedelta, timezone

PRINTER_STATUS_FLAGS = {
    1: "paused",
    2: "error",
    4: "pending_deletion",
    8: "paper_jam",
    16: "paper_out",
    32: "manual_feed",
    64: "paper_problem",
    128: "offline",
    256: "io_active",
    512: "busy",
    1024: "printing",
    2048: "output_bin_full",
    4096: "not_available",
    8192: "waiting",
    16384: "processing",
    32768: "initializing",
    65536: "warming_up",
    131072: "toner_low",
    262144: "no_toner",
    524288: "page_punt",
    1048576: "user_intervention",
    2097152: "out_of_memory",
    4194304: "door_open",
    8388608: "server_unknown",
    16777216: "power_save",
}

def run_powershell_json(command, timeout=15):
    """Run a fixed, read-only PowerShell query and parse its JSON output."""
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                '[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); ' + command,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8", errors="replace",
            timeout=timeout,
            shell=False,
            **no_console_window_options(),
            check=False,
        )

        if result.returncode != 0:
            return {
                "available": False,
                "data": [],
                "error": result.stderr.strip() or "PowerShell query failed.",
            }

        output = result.stdout.strip()

        if not output:
            return {
                "available": True,
                "data": [],
                "error": None,
            }

        parsed = json.loads(output)

        if parsed is None:
            parsed = []
        elif isinstance(parsed, dict):
            parsed = [parsed]

        if not isinstance(parsed, list) or any(not isinstance(item, dict) for item in parsed):
            return {"available": False, "data": [], "error": "Unexpected printer query response."}
        return {
            "available": True,
            "data": parsed,
            "error": None,
        }

    except subprocess.TimeoutExpired:
        return {
            "available": False,
            "data": [],
            "error": "PowerShell query timed out.",
        }

    except json.JSONDecodeError:
        return {
            "available": False,
            "data": [],
            "error": "PowerShell returned invalid JSON.",
        }

    except FileNotFoundError:
        return {
            "available": False,
            "data": [],
            "error": "PowerShell executable was not found.",
        }

    except Exception as exc:
        return {
            "available": False,
            "data": [],
            "error": str(exc),
        }

def normalize_list(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    return []

def get_printer_inventory():
    command = r"""
    $ErrorActionPreference = 'Stop'
    Get-Printer |
        Select-Object Name, PrinterStatus, DriverName, PortName,
                      Shared, Published |
        ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def get_windows_printer_details():
    command = r"""
    $ErrorActionPreference = 'Stop'
    Get-CimInstance Win32_Printer |
        Select-Object Name, Default, WorkOffline, PrinterStatus,
                      DetectedErrorState, ExtendedPrinterStatus,
                      DriverName, PortName |
        ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def get_printer_drivers():
    command = r"""
    $ErrorActionPreference = 'Stop'
    Get-PrinterDriver |
        Select-Object Name, Manufacturer, MajorVersion |
        ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def get_printer_ports():
    command = r"""
    $ErrorActionPreference = 'Stop'
    Get-PrinterPort |
        Select-Object Name, Description, PrinterHostAddress, PortNumber |
        ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def get_print_spooler_status():
    command = r"""
    $ErrorActionPreference = 'Stop'
    Get-CimInstance Win32_Service -Filter "Name='Spooler'" |
        Select-Object Name, State, StartMode, Status, ExitCode |
        ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def get_print_jobs():
    command = r"""
    $ErrorActionPreference = 'Stop'
    $jobs = @(
        foreach ($printer in Get-Printer) {
            Get-PrintJob -PrinterName $printer.Name -ErrorAction Stop |
                Select-Object PrinterName, ID, JobStatus, Size,
                    @{Name="SubmittedTime";Expression={if ($_.SubmittedTime) { ([datetime]$_.SubmittedTime).ToUniversalTime().ToString("o") }}}
        }
    )
    $jobs | ConvertTo-Json -Depth 5 -Compress
    """

    return run_powershell_json(command)

def decode_printer_status(value):
    """Decode the Windows printer status bit flags."""
    try:
        status_value = int(value)
        if status_value < 0:
            return ["unknown"]
    except (TypeError, ValueError):
        return ["unknown"]

    if status_value == 0:
        return ["normal"]

    labels = [
        label
        for flag, label in PRINTER_STATUS_FLAGS.items()
        if status_value & flag
    ]

    return labels or ["unknown"]

def generate_printer_findings(
    printers,
    printer_details,
    drivers,
    ports,
    spooler,
    jobs,
    availability=None,
):
    findings = []

    if availability:
        for section, result in availability.items():
            if not result.get("available", False):
                findings.append({
                    "id": f"printer_query_{section}",
                    "severity": "medium",
                    "title": f"{section.replace('_', ' ').title()} unavailable",
                    "description": result.get("error")
                    or "Windows did not return this diagnostic information.",
                    "recommendation": (
                        "Check Windows permissions and printer management "
                        "services. This missing information does not prove "
                        "that the printer is faulty."
                    ),
                })

    if not printers and (not availability or availability.get("printers", {}).get("available", True)):
        findings.append({
            "id": "no_printers_detected",
            "severity": "low",
            "title": "No installed printers detected",
            "description": "Windows did not report any installed printers.",
            "recommendation": (
                "If the employee needs printing, check the printer connection "
                "and Windows printer installation."
            ),
        })

    driver_names = {
        str(driver.get("Name", "")).strip().casefold()
        for driver in drivers
        if driver.get("Name")
    }

    port_names = {
        str(port.get("Name", "")).strip().casefold()
        for port in ports
        if port.get("Name")
    }

    for printer in printers:
        name = printer.get("Name") or "Unnamed printer"
        status_flags = decode_printer_status(
            printer.get("PrinterStatus")
        )

        if "unknown" in status_flags:
            findings.append({
                "id": f"printer_unknown_{name}",
                "severity": "medium",
                "title": f"Status unavailable for {name}",
                "description": "Windows returned no usable printer status.",
                "recommendation": "Check the printer queue and retry the scan.",
            })

        if "error" in status_flags or "pending_deletion" in status_flags:
            findings.append({
                "id": f"printer_status_{name}",
                "severity": "high",
                "title": f"Printer reports an error: {name}",
                "description": (
                    "Windows reports these status flags: "
                    + ", ".join(status_flags)
                    + "."
                ),
                "recommendation": (
                    "Check the physical printer, USB or network connection, "
                    "and Windows printer queue. Do not remove the printer "
                    "until its active jobs and dependencies are checked."
                ),
            })

        if "offline" in status_flags:
            findings.append({
                "id": f"printer_offline_{name}",
                "severity": "high",
                "title": f"Printer is offline: {name}",
                "description": "Windows reports the printer as offline.",
                "recommendation": (
                    "Check power, cable or network connectivity, and the "
                    "printer's own display."
                ),
            })

        attention_flags = {"paused", "paper_jam", "paper_out", "paper_problem", "toner_low",
                           "no_toner", "door_open", "user_intervention", "output_bin_full",
                           "out_of_memory", "not_available", "server_unknown"}
        if attention_flags.intersection(status_flags):
            findings.append({"id": f"printer_attention_{name}", "severity": "medium",
                             "title": f"Printer needs attention: {name}",
                             "description": ", ".join(sorted(attention_flags.intersection(status_flags))),
                             "recommendation": "Check the printer display and print queue."})

        if not printer.get("DriverName"):
            findings.append({
                "id": f"printer_driver_missing_{name}",
                "severity": "medium",
                "title": f"Printer driver information missing: {name}",
                "description": "Windows did not report a driver name.",
                "recommendation": (
                    "Check the installed printer driver in Windows."
                ),
            })
        elif (not availability or availability.get("drivers", {}).get("available", True)) and str(printer.get("DriverName")).strip().casefold() not in driver_names:
            findings.append({
                "id": f"printer_driver_unlisted_{name}",
                "severity": "medium",
                "title": f"Printer driver not found in inventory: {name}",
                "description": (
                    "The printer references a driver that was not returned "
                    "by the installed driver inventory."
                ),
                "recommendation": (
                    "Verify the driver installation and compatibility."
                ),
            })

        port_name = str(printer.get("PortName") or "").strip().casefold()

        if port_name and (not availability or availability.get("ports", {}).get("available", True)) and port_name not in port_names:
            findings.append({
                "id": f"printer_port_missing_{name}",
                "severity": "medium",
                "title": f"Printer port not found: {name}",
                "description": (
                    f"The configured port '{printer.get('PortName')}' "
                    "was not found in the Windows port inventory."
                ),
                "recommendation": (
                    "Check the printer's configured USB or network port."
                ),
            })

    details_by_name = {
        str(item.get("Name", "")).strip().casefold(): item
        for item in printer_details
        if item.get("Name")
    }

    for printer in printers:
        name = str(printer.get("Name") or "").strip()
        details = details_by_name.get(name.casefold(), {})

        if details.get("WorkOffline") is True:
            findings.append({
                "id": f"printer_work_offline_{name}",
                "severity": "high",
                "title": f"Printer is configured to work offline: {name}",
                "description": (
                    "Windows reports WorkOffline as enabled."
                ),
                "recommendation": (
                    "Check the printer connection and Windows printer "
                    "offline setting."
                ),
            })

    if not spooler:
        findings.append({
            "id": "spooler_information_missing",
            "severity": "medium",
            "title": "Print Spooler information unavailable",
            "description": (
                "Windows did not return the Print Spooler service status."
            ),
            "recommendation": (
                "Check whether the Windows Print Spooler service can be queried."
            ),
        })
    else:
        state = str(spooler[0].get("State") or "").casefold()

        if not state or state == "unknown":
            findings.append({"id": "spooler_state_unknown", "severity": "medium",
                             "title": "Print Spooler state unavailable",
                             "description": "Windows returned no usable service state.",
                             "recommendation": "Check the service status in Windows."})
        elif state != "running":
            findings.append({
                "id": "spooler_not_running",
                "severity": "high",
                "title": "Print Spooler is not running",
                "description": (
                    f"Windows reports the service state as "
                    f"'{spooler[0].get('State')}'."
                ),
                "recommendation": (
                    "Check the Print Spooler service and Windows event logs. "
                    "WITDA does not restart services automatically."
                ),
            })

    now = datetime.now(timezone.utc)

    for job in jobs:
        submitted = job.get("SubmittedTime")
        if not submitted:
            continue

        try:
            submitted_time = datetime.fromisoformat(
                str(submitted).replace("Z", "+00:00")
            )

            if submitted_time.tzinfo is None:
                submitted_time = submitted_time.replace(
                    tzinfo=timezone.utc
                )

            if now - submitted_time > timedelta(hours=24):
                findings.append({
                    "id": (
                        f"stale_print_job_{job.get('PrinterName')}_"
                        f"{job.get('ID')}"
                    ),
                    "severity": "medium",
                    "title": "Potentially stale print job detected",
                    "description": (
                        f"Job {job.get('ID')} on "
                        f"{job.get('PrinterName')} was submitted more "
                        "than 24 hours ago."
                    ),
                    "recommendation": (
                        "Ask the user whether the job is still required. "
                        "Review the queue before taking any action."
                    ),
                })

        except (TypeError, ValueError):
            continue

    return findings

def determine_printer_status(findings):
    severities = {
        finding.get("severity")
        for finding in findings
    }

    if "high" in severities:
        return "critical"

    if "medium" in severities:
        return "warning"

    return "normal"

def run_printer_diagnostic():
    queries = {
        "printers": get_printer_inventory,
        "printer_details": get_windows_printer_details,
        "drivers": get_printer_drivers,
        "ports": get_printer_ports,
        "spooler": get_print_spooler_status,
        "jobs": get_print_jobs,
    }
    with ThreadPoolExecutor(max_workers=3) as executor:
        pending = {name: executor.submit(query) for name, query in queries.items()}
        results = {name: future.result() for name, future in pending.items()}

    availability = results

    printers = normalize_list(results["printers"]["data"])
    printer_details = normalize_list(
        results["printer_details"]["data"]
    )
    drivers = normalize_list(results["drivers"]["data"])
    ports = normalize_list(results["ports"]["data"])
    spooler = normalize_list(results["spooler"]["data"])
    jobs = normalize_list(results["jobs"]["data"])

    findings = generate_printer_findings(
        printers=printers,
        printer_details=printer_details,
        drivers=drivers,
        ports=ports,
        spooler=spooler,
        jobs=jobs,
        availability=availability,
    )

    default_printers = [
        item for item in printer_details
        if item.get("Default") is True
    ]

    if printers and not default_printers and results["printer_details"]["available"]:
        findings.append({
            "id": "default_printer_missing",
            "severity": "medium",
            "title": "Default printer not identified",
            "description": (
                "Windows did not identify a default printer."
            ),
            "recommendation": (
                "Check the Windows default printer configuration."
            ),
        })

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "module": "Printer Diagnostics",
        "summary": {
            "printer_count": len(printers) if results["printers"]["available"] else None,
            "driver_count": len(drivers) if results["drivers"]["available"] else None,
            "port_count": len(ports) if results["ports"]["available"] else None,
            "print_job_count": len(jobs) if results["jobs"]["available"] else None,
            "default_printer": (
                default_printers[0].get("Name")
                if default_printers else None
            ),
            "spooler_status": (
                spooler[0].get("State")
                if spooler else "unavailable"
            ),
        },
        "availability": {name: {"available": result["available"], "error": result.get("error")} for name, result in results.items()},
        "printers": printers,
        "printer_details": printer_details,
        "drivers": drivers,
        "ports": ports,
        "spooler": spooler,
        "jobs": jobs,
        "findings": findings,
        "overall_status": determine_printer_status(findings),
        "limitations": [
            "Printer status is based on information reported by Windows.",
            "A detected error does not prove physical hardware failure.",
            "Printer queue contents are inspected but never modified.",
            "No printer settings, drivers, services or jobs are changed.",
        ],
    }