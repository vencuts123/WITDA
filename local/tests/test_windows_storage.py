
from app.diagnostics import windows_storage

def test_normal_windows_storage_status():
    assert (
        windows_storage.determine_windows_storage_status([])
        == "normal"
    )

def test_low_severity_status():
    findings = [{"severity": "low"}]

    assert (
        windows_storage.determine_windows_storage_status(findings)
        == "normal"
    )

def test_medium_severity_status():
    findings = [{"severity": "medium"}]

    assert (
        windows_storage.determine_windows_storage_status(findings)
        == "warning"
    )

def test_high_severity_status():
    findings = [{"severity": "high"}]

    assert (
        windows_storage.determine_windows_storage_status(findings)
        == "critical"
    )

def test_high_severity_overrides_medium():
    findings = [
        {"severity": "medium"},
        {"severity": "high"},
    ]

    assert (
        windows_storage.determine_windows_storage_status(findings)
        == "critical"
    )

def test_critical_disk_space():
    windows_info = {"is_windows": True}

    storage_info = {
        "available": True,
        "partitions": [
            {
                "mountpoint": "C:\\",
                "free_percent": 5,
            }
        ],
    }

    physical_health = {"disks": []}

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert any(
        item["name"] == "Critically low disk space"
        and item["severity"] == "high"
        for item in findings
    )

def test_low_disk_space_warning():
    windows_info = {"is_windows": True}

    storage_info = {
        "available": True,
        "partitions": [
            {
                "mountpoint": "C:\\",
                "free_percent": 15,
            }
        ],
    }

    physical_health = {"disks": []}

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert any(
        item["name"] == "Low disk space"
        and item["severity"] == "medium"
        for item in findings
    )

def test_healthy_disk_has_no_health_finding():
    windows_info = {"is_windows": True}
    storage_info = {
        "available": True,
        "partitions": [],
    }

    physical_health = {
        "disks": [
            {
                "name": "Test SSD",
                "health_status": "Healthy",
            }
        ]
    }

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert not any(
        "Physical disk health" in item["name"]
        for item in findings
    )

def test_unhealthy_physical_disk():
    windows_info = {"is_windows": True}
    storage_info = {
        "available": True,
        "partitions": [],
    }

    physical_health = {
        "disks": [
            {
                "name": "Test SSD",
                "health_status": "Unhealthy",
            }
        ]
    }

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert any(
        item["name"] == "Physical disk health problem"
        and item["severity"] == "high"
        for item in findings
    )

def test_unavailable_storage_information():
    windows_info = {"is_windows": True}

    storage_info = {
        "available": False,
        "partitions": [],
    }

    physical_health = {"disks": []}

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert any(
        item["name"] == "Storage information unavailable"
        for item in findings
    )

def test_non_windows_environment():
    windows_info = {"is_windows": False}

    storage_info = {
        "available": True,
        "partitions": [],
    }

    physical_health = {"disks": []}

    findings = windows_storage.generate_windows_storage_findings(
        windows_info,
        storage_info,
        physical_health,
    )

    assert any(
        item["name"] == "Windows environment not detected"
        for item in findings
    )