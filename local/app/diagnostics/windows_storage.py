
from concurrent.futures import ThreadPoolExecutor
import json
import platform
import subprocess
from app.services.process_utils import no_console_window_options
import socket
from datetime import datetime, timezone

import psutil

def run_powershell(command, timeout=12):
    """Run a fixed, read-only PowerShell diagnostic command."""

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
                "success": False,
                "data": None,
                "error": result.stderr.strip() or "PowerShell command failed.",
            }

        return {
            "success": True,
            "data": result.stdout.strip(),
            "error": None,
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "data": None,
            "error": "PowerShell command timed out.",
        }

    except Exception as exc:
        return {
            "success": False,
            "data": None,
            "error": str(exc),
        }

def get_windows_information():
    """Collect basic Windows and computer information."""

    system = platform.system()
    release = platform.release()
    version = platform.version()

    build = None

    if version:
        parts = version.split(".")
        if parts and parts[-1].isdigit():
            build = parts[-1]

    try:
        boot_timestamp = psutil.boot_time()
        boot_time = datetime.fromtimestamp(
            boot_timestamp,
            tz=timezone.utc,
        )

        uptime_seconds = max(
            0,
            int(datetime.now(timezone.utc).timestamp() - boot_timestamp),
        )

    except Exception:
        boot_time = None
        uptime_seconds = None

    return {
        "hostname": socket.gethostname(),
        "operating_system": system,
        "windows_release": release if system == "Windows" else None,
        "windows_version": version if system == "Windows" else None,
        "build_number": build if system == "Windows" else None,
        "architecture": platform.machine(),
        "processor": platform.processor(),
        "is_windows": system == "Windows",
        "boot_time": (
            boot_time.isoformat()
            if boot_time else None
        ),
        "uptime_seconds": uptime_seconds,
    }

def get_storage_information():
    """Collect mounted disk partition capacity information."""

    partitions = []
    errors = []
    seen_mountpoints = set()

    try:
        detected_partitions = psutil.disk_partitions(all=False)

    except Exception as exc:
        return {
            "available": False,
            "partitions": [],
            "errors": [str(exc)],
        }

    for partition in detected_partitions:

        mountpoint = partition.mountpoint

        if not mountpoint or mountpoint in seen_mountpoints:
            continue

        seen_mountpoints.add(mountpoint)

        if any(flag in partition.opts.lower() for flag in ("cdrom", "remote")):
            continue

        try:
            usage = psutil.disk_usage(mountpoint)

            total = usage.total
            used = usage.used
            free = usage.free

            free_percent = (
                (free / total) * 100
                if total > 0 else None
            )

            partitions.append({
                "device": partition.device,
                "mountpoint": mountpoint,
                "filesystem": partition.fstype,
                "total_gb": round(total / (1024 ** 3), 2),
                "used_gb": round(used / (1024 ** 3), 2),
                "free_gb": round(free / (1024 ** 3), 2),
                "free_percent": round(free_percent, 2) if free_percent is not None else None,
            })

        except PermissionError:
            errors.append(
                f"Access denied while reading {mountpoint}."
            )

        except Exception as exc:
            errors.append(
                f"Unable to inspect {mountpoint}: {exc}"
            )

    return {
        "available": bool(partitions) or not errors,
        "partitions": partitions,
        "errors": errors,
    }

def get_physical_disk_health():
    """
    Collect physical disk health when supported by Windows.

    Only reads health information. No disk changes are made.
    """

    command = (
        "Get-PhysicalDisk -ErrorAction Stop | "
        "Select-Object FriendlyName, Size, "
        "@{Name='MediaType';Expression={[string]$_.MediaType}}, "
        "@{Name='HealthStatus';Expression={[string]$_.HealthStatus}}, "
        "@{Name='OperationalStatus';Expression={@($_.OperationalStatus | ForEach-Object {[string]$_})}} | "
        "ConvertTo-Json -Compress"
    )

    result = run_powershell(command, timeout=25)

    if not result["success"]:
        return {
            "available": False,
            "disks": [],
            "error": result["error"],
        }

    output = result["data"]

    if not output:
        return {
            "available": True,
            "disks": [],
            "error": None,
        }

    try:
        data = json.loads(output)

        if isinstance(data, dict):
            data = [data]

        if not isinstance(data, list):
            raise ValueError("Unexpected disk health response.")

        disks = []

        for item in data:
            size = item.get("Size")

            disks.append({
                "name": item.get("FriendlyName"),
                "media_type": item.get("MediaType"),
                "health_status": item.get("HealthStatus"),
                "operational_status": item.get("OperationalStatus"),
                "size_gb": (
                    round(int(size) / (1024 ** 3), 2)
                    if size is not None else None
                ),
            })

        return {
            "available": True,
            "disks": disks,
            "error": None,
        }

    except Exception as exc:
        return {
            "available": False,
            "disks": [],
            "error": str(exc),
        }

def generate_windows_storage_findings(
    windows_info,
    storage_info,
    physical_health,
):
    """Generate findings and recommendations."""

    findings = []

    if not windows_info.get("is_windows"):
        findings.append({
            "name": "Windows environment not detected",
            "severity": "low",
            "message": (
                "This diagnostic module is designed for Windows systems."
            ),
            "recommendation": (
                "Run the diagnostic on a supported Windows computer."
            ),
        })

    partitions = storage_info.get("partitions", [])

    if not storage_info.get("available"):
        findings.append({
            "name": "Storage information unavailable",
            "severity": "medium",
            "message": "The system disk information could not be collected.",
            "recommendation": (
                "Check disk access permissions and system availability."
            ),
        })

    elif not partitions:
        findings.append({
            "name": "No accessible disk partitions detected",
            "severity": "low",
            "message": "No mounted disk partitions were available for analysis.",
            "recommendation": (
                "Check whether local storage devices are connected and accessible."
            ),
        })

    if storage_info.get("errors") and partitions:
        findings.append({"name": "Some storage measurements unavailable", "severity": "medium",
                         "message": "; ".join(storage_info["errors"]),
                         "recommendation": "Check access to the affected drives."})
    for partition in partitions:

        free_percent = partition.get("free_percent")

        if free_percent is None:
            findings.append({"name": "Drive capacity unavailable", "severity": "medium",
                             "message": f"{partition.get('mountpoint', 'Drive')} capacity is unknown.",
                             "recommendation": "Check drive access and rerun diagnostics."})
            continue

        drive = partition.get("mountpoint", "Unknown drive")

        if free_percent < 10:
            findings.append({
                "name": "Critically low disk space",
                "severity": "high",
                "message": (
                    f"{drive} has only {free_percent}% free space."
                ),
                "recommendation": (
                    "Review disk usage and free space using approved "
                    "company storage procedures."
                ),
            })

        elif free_percent < 20:
            findings.append({
                "name": "Low disk space",
                "severity": "medium",
                "message": (
                    f"{drive} has only {free_percent}% free space."
                ),
                "recommendation": (
                    "Review large files, temporary files and available "
                    "storage capacity."
                ),
            })

    if physical_health.get("available") is False or (
        physical_health.get("available") is True and not physical_health.get("disks")
    ):
        findings.append({"name": "Physical disk health unavailable", "severity": "medium",
                         "message": physical_health.get("error") or "No physical disk telemetry returned.",
                         "recommendation": "Check storage-provider access; a missing reading does not establish failure."})

    for disk in physical_health.get("disks", []):

        health = str(
            disk.get("health_status") or ""
        ).lower()

        disk_name = disk.get("name") or "Unknown physical disk"

        if health == "unhealthy":
            findings.append({
                "name": "Physical disk health problem",
                "severity": "high",
                "message": (
                    f"{disk_name} reports an unhealthy status."
                ),
                "recommendation": (
                    "Back up important work data and request "
                    "hardware inspection by IT support."
                ),
            })

        elif health == "warning":
            findings.append({
                "name": "Physical disk health warning",
                "severity": "medium",
                "message": (
                    f"{disk_name} reports a health warning."
                ),
                "recommendation": (
                    "Arrange a disk health inspection and review "
                    "the manufacturer's diagnostic information."
                ),
            })

        elif health != "healthy":
            findings.append({"name": "Physical disk health unknown", "severity": "medium",
                             "message": f"{disk_name} returned no recognized health state.",
                             "recommendation": "Verify disk condition using the supported storage provider."})

    return findings

def determine_windows_storage_status(findings):

    severities = {
        item.get("severity")
        for item in findings
    }

    if "high" in severities:
        return "critical"

    if "medium" in severities:
        return "warning"

    return "normal"

def run_windows_storage_diagnostic():

    with ThreadPoolExecutor(max_workers=2) as executor:
        physical = executor.submit(get_physical_disk_health)
        windows_info = get_windows_information()
        storage_info = get_storage_information()
        physical_health = physical.result()

    findings = generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    return {
        "diagnostic_id": __import__("uuid").uuid4().__str__(),
        "category": "Windows and Storage Diagnostics",
        "timestamp": datetime.now(timezone.utc).isoformat(),

        "windows": windows_info,

        "storage": storage_info,

        "physical_disk_health": physical_health,

        "findings": findings,

        "overall_status": determine_windows_storage_status(findings),

        "limitations": [
            "Disk capacity is based on mounted partitions accessible to the process.",
            "Some protected or inaccessible partitions may not be inspected.",
            "Physical disk health depends on Windows storage provider support.",
            "A Healthy status does not guarantee that a disk will never fail.",
            "No automatic repair or storage modification is performed.",
        ],
    }