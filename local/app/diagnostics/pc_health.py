
import platform
import socket
import time
import uuid
from datetime import datetime, timezone

import psutil


def get_cpu_model():
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            value, _ = winreg.QueryValueEx(
                key, "ProcessorNameString"
            )
            return value.strip()

    except Exception:
        return platform.processor() or "Unavailable"


def get_windows_information():
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        ) as key:

            def read_value(name):
                try:
                    value, _ = winreg.QueryValueEx(key, name)
                    return str(value)
                except OSError:
                    return "Unavailable"

            return {
                "edition": read_value("ProductName"),
                "display_version": read_value("DisplayVersion"),
                "build": read_value("CurrentBuild"),
            }

    except Exception:
        return {
            "edition": platform.platform(),
            "display_version": "Unavailable",
            "build": "Unavailable",
        }


def get_disk_information():
    disks = []

    for partition in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(partition.mountpoint)

            disks.append({
                "device": partition.device,
                "mountpoint": partition.mountpoint,
                "filesystem": partition.fstype or "Unknown",
                "total_gb": round(usage.total / (1024 ** 3), 2),
                "used_gb": round(usage.used / (1024 ** 3), 2),
                "free_gb": round(usage.free / (1024 ** 3), 2),
                "free_percent": round(
                    usage.free / usage.total * 100, 1
                ) if usage.total else None,
            })

        except (PermissionError, OSError):
            continue

    return disks


def generate_findings(cpu_percent, memory_percent, disks):
    findings = []

    if cpu_percent >= 85:
        findings.append({
            "name": "High CPU utilisation",
            "severity": "medium",
            "value": f"{cpu_percent}%",
            "message": "CPU usage was high during this sample.",
            "recommendation": (
                "Check Task Manager for resource-intensive applications. "
                "Repeat the test to confirm whether the issue persists."
            )
        })

    if memory_percent >= 90:
        findings.append({
            "name": "High memory utilisation",
            "severity": "medium",
            "value": f"{memory_percent}%",
            "message": "Available physical memory is relatively low.",
            "recommendation": (
                "Review memory usage in Task Manager."
            )
        })

    for disk in disks:
        free = disk["free_percent"]

        if free is None:
            continue

        if free < 10:
            severity = "high"
            name = "Low disk space"

        elif free < 20:
            severity = "medium"
            name = "Disk space getting low"

        else:
            continue

        findings.append({
            "name": name,
            "severity": severity,
            "value": f'{disk["device"]}: {free}% free',
            "message": "Available storage is below the project threshold.",
            "recommendation": (
                "Investigate storage usage and follow the organisation's "
                "data-retention policy before removing files."
            )
        })

    return findings


def run_pc_health_diagnostic():

    memory = psutil.virtual_memory()

    # Measure CPU utilisation over one second.
    cpu_percent = psutil.cpu_percent(interval=1)

    disks = get_disk_information()
    windows = get_windows_information()

    uptime_seconds = max(
        0, int(time.time() - psutil.boot_time())
    )

    findings = generate_findings(
        cpu_percent,
        memory.percent,
        disks
    )

    return {
        "diagnostic_id": str(uuid.uuid4()),
        "category": "PC Health",
        "timestamp": datetime.now(timezone.utc).isoformat(),

        "device": {
            "hostname": socket.gethostname(),
            "operating_system": windows,
            "architecture": platform.machine(),
            "cpu_model": get_cpu_model(),
            "logical_processors": psutil.cpu_count(logical=True),
            "physical_cores": psutil.cpu_count(logical=False),
        },

        "performance": {
            "cpu_usage_percent": cpu_percent,
            "ram_total_gb": round(
                memory.total / (1024 ** 3), 2
            ),
            "ram_used_gb": round(
                memory.used / (1024 ** 3), 2
            ),
            "ram_available_gb": round(
                memory.available / (1024 ** 3), 2
            ),
            "ram_usage_percent": memory.percent,
        },

        "storage": disks,

        "uptime": {
            "seconds": uptime_seconds,
            "hours": round(uptime_seconds / 3600, 2),
            "days": round(uptime_seconds / 86400, 2),
        },

        "findings": findings,

        "overall_status": "warning" if findings else "normal",

        "limitations": [
            "Read-only diagnostic snapshot.",
            "CPU usage is measured over a one-second interval.",
            "Thresholds are preliminary project rules.",
            "A warning does not prove a hardware fault."
        ]
    }
