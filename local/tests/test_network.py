from app.diagnostics import network


def normal_network_data():
    adapters = [
        {
            "name": "Wi-Fi",
            "is_up": True,
            "ipv4": ["10.147.113.21"],
        }
    ]

    configuration = {
        "available": True,
        "default_gateways": [
            {
                "NextHop": "10.147.113.216",
                "InterfaceAlias": "Wi-Fi",
            }
        ],
        "dns_servers": [],
        "error": None,
    }

    dns = {
        "success": True,
        "message": "DNS resolution succeeded.",
    }

    gateway_test = {
        "command_completed": True,
        "packets_received": 4,
        "packet_loss_percent": 0,
        "ping_success": True,
    }

    public_ping = {
        "command_completed": True,
        "packets_received": 4,
        "packet_loss_percent": 0,
        "ping_success": True,
    }

    https = {
        "success": True,
        "message": "HTTPS connection succeeded.",
    }

    return (
        adapters,
        configuration,
        dns,
        gateway_test,
        public_ping,
        https,
    )


def test_normal_network_has_no_findings():
    data = normal_network_data()

    findings = network.generate_network_findings(*data)

    assert findings == []


def test_dns_failure_is_detected():
    data = list(normal_network_data())

    data[2] = {
        "success": False,
        "message": "DNS lookup timed out.",
    }

    findings = network.generate_network_findings(*data)

    assert any(
        finding["name"] == "DNS resolution failed"
        and finding["severity"] == "high"
        for finding in findings
    )


def test_unavailable_configuration_is_low_severity():
    data = list(normal_network_data())

    data[1] = {
        "available": False,
        "default_gateways": [],
        "dns_servers": [],
        "error": "PowerShell configuration query failed.",
    }

    findings = network.generate_network_findings(*data)

    configuration_findings = [
        finding for finding in findings
        if finding["name"] == "Network configuration unavailable"
    ]

    assert len(configuration_findings) == 1
    assert configuration_findings[0]["severity"] == "low"


def test_https_certificate_failure_is_detected():
    data = list(normal_network_data())

    data[5] = {
        "success": False,
        "message": "TLS certificate verification failed.",
    }

    findings = network.generate_network_findings(*data)

    assert any(
        finding["name"] == "HTTPS connectivity test failed"
        and finding["severity"] == "high"
        and "TLS certificate" in finding["message"]
        for finding in findings
    )


def test_default_gateway_is_detected_correctly(monkeypatch):
    adapters, configuration, dns, gateway_test, public_ping, https = (
        normal_network_data()
    )

    monkeypatch.setattr(
        network,
        "get_network_adapters",
        lambda: adapters,
    )

    monkeypatch.setattr(
        network,
        "get_windows_ip_configuration",
        lambda: configuration,
    )

    monkeypatch.setattr(
        network,
        "test_dns_resolution",
        lambda: dns,
    )

    monkeypatch.setattr(
        network,
        "ping_host",
        lambda host: gateway_test if host == "10.147.113.216" else public_ping,
    )

    monkeypatch.setattr(
        network,
        "test_https_connectivity",
        lambda: https,
    )

    result = network.run_network_diagnostic()

    assert result["detected_default_gateway"] == "10.147.113.216"
    assert result["gateway_interface"] == "Wi-Fi"
    assert result["overall_status"] == "normal"
    assert result["findings"] == []
    assert result["tests"]["dns_resolution"]["success"] is True
    assert result["tests"]["https_connectivity"]["success"] is True


def test_blocked_public_ping_does_not_report_high_severity():
    data = list(normal_network_data())

    data[4] = {
        "command_completed": True,
        "packets_received": 0,
        "packet_loss_percent": 100,
        "ping_success": False,
    }

    findings = network.generate_network_findings(*data)

    public_ping_findings = [
        finding for finding in findings
        if finding["name"] == "Public IP did not respond to ping"
    ]

    assert len(public_ping_findings) == 1
    assert public_ping_findings[0]["severity"] == "low"
    assert not any(
        finding["severity"] == "high"
        for finding in public_ping_findings
    )


import pytest


@pytest.mark.parametrize(
    "findings, expected_status",
    [
        ([], "normal"),

        (
            [{"severity": "low"}],
            "normal",
        ),

        (
            [{"severity": "medium"}],
            "warning",
        ),

        (
            [{"severity": "high"}],
            "critical",
        ),

        (
            [
                {"severity": "medium"},
                {"severity": "high"},
            ],
            "critical",
        ),

        (
            [
                {"severity": "low"},
                {"severity": "medium"},
            ],
            "warning",
        ),
    ],
)
def test_network_overall_status(findings, expected_status):

    result = network.determine_network_status(findings)

    assert result == expected_status