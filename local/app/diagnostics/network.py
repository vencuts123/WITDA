
import json
import platform
import re
import socket
import subprocess
from app.services.process_utils import no_console_window_options
import time
import uuid

from datetime import datetime, timezone

import psutil

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

DNS_TEST_HOST = "example.com"
PING_TEST_IP = "1.1.1.1"
HHTTPS_TEST_URL = "https://www.microsoft.com"

# --------------------------------------------------
# 1. SAFE COMMAND EXECUTION
# --------------------------------------------------

def run_command(arguments, timeout=8):
    """
    Execute a fixed command without using a shell.
    Never accept arbitrary user-provided commands.
    """

    try:
        result = subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=False,
            **no_console_window_options()
        )

        return {
            "success": result.returncode == 0,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "stdout": "",
            "stderr": "Command timed out",
            "returncode": None
        }

    except OSError as error:
        return {
            "success": False,
            "stdout": "",
            "stderr": str(error),
            "returncode": None
        }

# --------------------------------------------------
# 2. NETWORK ADAPTER INFORMATION
# --------------------------------------------------

def get_network_adapters():

    adapters = []

    addresses = psutil.net_if_addrs()
    statistics = psutil.net_if_stats()

    for name, address_list in addresses.items():

        stats = statistics.get(name)

        ipv4 = []
        ipv6 = []
        mac_address = None

        for address in address_list:

            if address.family == socket.AF_INET:
                ipv4.append({
                    "address": address.address,
                    "netmask": address.netmask
                })

            elif address.family == socket.AF_INET6:
                ipv6.append(address.address.split("%")[0])

            elif getattr(psutil, "AF_LINK", None) == address.family:
                mac_address = address.address

        adapters.append({
            "name": name,
            "is_up": stats.isup if stats else None,
            "speed_mbps": stats.speed if stats else None,
            "mtu": stats.mtu if stats else None,
            "mac_address": mac_address,
            "ipv4": ipv4,
            "ipv6": ipv6
        })

    return adapters

# --------------------------------------------------
# 3. WINDOWS GATEWAY AND DNS CONFIGURATION
# --------------------------------------------------

def get_windows_ip_configuration():

    if platform.system() != "Windows":
        return {
            "available": False,
            "error": "Windows configuration unavailable.",
            "default_gateways": [],
            "dns_servers": []
        }

    command = r"""
    $routes = @(
        Get-NetRoute -AddressFamily IPv4 `
            -DestinationPrefix '0.0.0.0/0' `
            -ErrorAction SilentlyContinue |
        Sort-Object RouteMetric, InterfaceIndex |
        Select-Object -First 10 `
            InterfaceAlias, InterfaceIndex, NextHop, RouteMetric
    )

    $dns = @(
        Get-DnsClientServerAddress -AddressFamily IPv4 `
            -ErrorAction SilentlyContinue |
        Where-Object { $_.ServerAddresses.Count -gt 0 } |
        Select-Object InterfaceAlias, InterfaceIndex, ServerAddresses
    )

    $result = [PSCustomObject]@{
        default_gateways = $routes
        dns_servers = $dns
    }

    $result | ConvertTo-Json -Depth 5 -Compress
    """

    result = run_command(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            command
        ],
        timeout=12
    )

    if not result["success"]:
        return {
            "available": False,
            "error": result["stderr"] or "PowerShell query failed.",
            "default_gateways": [],
            "dns_servers": []
        }

    try:

        data = json.loads(result["stdout"])

        if not isinstance(data, dict):
            raise ValueError("Unexpected configuration response.")

        gateways = data.get("default_gateways") or []
        dns_servers = data.get("dns_servers") or []

        if isinstance(gateways, dict):
            gateways = [gateways]

        if isinstance(dns_servers, dict):
            dns_servers = [dns_servers]

        return {
            "available": True,
            "default_gateways": gateways,
            "dns_servers": dns_servers,
            "error": None
        }

    except (json.JSONDecodeError, ValueError, TypeError):

        return {
            "available": False,
            "error": "Could not parse Windows network configuration.",
            "default_gateways": [],
            "dns_servers": []
        }

# --------------------------------------------------
# 4. PING TEST
# --------------------------------------------------

def ping_host(host, count=4):

    """
    Perform a limited ICMP connectivity test.

    A failed ping does not conclusively prove that
    the destination is offline.
    """

    if platform.system() == "Windows":

        arguments = [
            "ping.exe",
            "-n", str(count),
            "-w", "1500",
            host
        ]

    else:

        arguments = [
            "ping",
            "-c", str(count),
            "-W", "2",
            host
        ]

    result = run_command(arguments, timeout=12)

    output = result["stdout"]

    if platform.system() == "Windows":
        replies = len(
            re.findall(r"Reply from", output, re.IGNORECASE)
        )
    else:
        replies = len(
            re.findall(r"bytes from", output, re.IGNORECASE)
        )

    loss_percent = round(
        ((count - replies) / count) * 100, 1
    )

    latency_values = re.findall(
        r"time[=<]\s*([\d.]+)\s*ms",
        output,
        re.IGNORECASE
    )

    latencies = [
        float(value) for value in latency_values
    ]

    return {
        "target": host,
        "packets_sent": count,
        "packets_received": replies,
        "packet_loss_percent": loss_percent,
        "average_latency_ms": (
            round(sum(latencies) / len(latencies), 2)
            if latencies else None
        ),
        "command_completed": result["returncode"] is not None,
        "ping_success": replies > 0,
        "raw_summary": output[-1200:]
    }

# --------------------------------------------------
# 5. DNS RESOLUTION TEST
# --------------------------------------------------

def test_dns_resolution():

    start = time.perf_counter()

    try:

        results = socket.getaddrinfo(
            DNS_TEST_HOST,
            443,
            type=socket.SOCK_STREAM
        )

        elapsed = round(
            (time.perf_counter() - start) * 1000, 2
        )

        addresses = sorted({
            item[4][0] for item in results
        })

        return {
            "success": True,
            "hostname": DNS_TEST_HOST,
            "resolved_addresses": addresses[:5],
            "response_time_ms": elapsed,
            "message": "DNS resolution successful."
        }

    except socket.gaierror as error:

        elapsed = round(
            (time.perf_counter() - start) * 1000, 2
        )

        return {
            "success": False,
            "hostname": DNS_TEST_HOST,
            "resolved_addresses": [],
            "response_time_ms": elapsed,
            "message": f"DNS resolution failed: {error}"
        }

# --------------------------------------------------
# 6. HTTPS CONNECTIVITY TEST
# --------------------------------------------------


def test_https_connectivity():

    """
    Test HTTPS connectivity using Google's lightweight
    generate_204 endpoint.

    TLS certificate verification remains enabled.
    HTTP 200 and 204 are treated as successful responses.
    """

    start = time.perf_counter()

    try:
        result = subprocess.run(
            [
                "curl.exe",
                "--silent",
                "--show-error",
                "--location",
                "--connect-timeout", "5",
                "--max-time", "10",
                "--output", "NUL",
                "--write-out", "%{http_code}|%{time_total}",
                "https://www.google.com/generate_204"
            ],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
            shell=False,
            **no_console_window_options()
        )

        elapsed = round(
            (time.perf_counter() - start) * 1000, 2
        )

        status_code = None
        response_time = None

        try:
            status_text, time_text = (
                result.stdout.strip().split("|", 1)
            )

            status_code = int(status_text)
            response_time = round(
                float(time_text) * 1000, 2
            )

        except (ValueError, TypeError):
            pass

        success = (
            result.returncode == 0
            and status_code in (200, 204)
        )

        error_text = result.stderr.strip()

        if success:
            message = (
                "HTTPS connection and certificate "
                "verification succeeded."
            )

        elif result.returncode == 60 or "certificate" in error_text.lower():
            message = (
                "HTTPS certificate validation failed. "
                "Check the certificate chain, hostname "
                "or network inspection."
            )

        elif result.returncode == 28:
            message = "HTTPS request timed out."

        else:
            message = (
                error_text[:400]
                if error_text
                else "HTTPS endpoint did not return HTTP 200 or 204."
            )

        return {
            "success": success,
            "status_code": status_code,
            "response_time_ms": response_time,
            "elapsed_time_ms": elapsed,
            "message": message,
            "error_details": error_text[:500]
        }

    except FileNotFoundError:
        return {
            "success": False,
            "status_code": None,
            "response_time_ms": None,
            "elapsed_time_ms": None,
            "message": "Windows curl.exe was not found.",
            "error_details": ""
        }

    except subprocess.TimeoutExpired:
        elapsed = round(
            (time.perf_counter() - start) * 1000, 2
        )

        return {
            "success": False,
            "status_code": None,
            "response_time_ms": None,
            "elapsed_time_ms": elapsed,
            "message": "HTTPS diagnostic timed out.",
            "error_details": ""
        }

    except OSError as error:
        return {
            "success": False,
            "status_code": None,
            "response_time_ms": None,
            "elapsed_time_ms": None,
            "message": "HTTPS diagnostic could not execute.",
            "error_details": str(error)[:500]
        }

# --------------------------------------------------
# 7. NETWORK FINDINGS ENGINE
# --------------------------------------------------

def generate_network_findings(
    adapters,
    configuration,
    dns,
    gateway_test,
    public_ping,
    https
):

    findings = []

    active_adapters = [
        adapter for adapter in adapters
        if adapter["is_up"] is True
        and adapter["ipv4"]
    ]

    if not active_adapters:

        findings.append({
            "name": "No active IPv4 network adapter detected",
            "severity": "high",
            "message": (
                "No adapter with an active status and "
                "IPv4 address was detected."
            ),
            "recommendation": (
                "Check Wi-Fi or Ethernet connection, adapter "
                "status and IP configuration."
            )
        })

    gateways = configuration.get("default_gateways", [])

    has_gateway = any(
        isinstance(route.get("NextHop"), str)
        and route["NextHop"].strip()
        and route["NextHop"] != "0.0.0.0"
        for route in gateways
    )

    if (
        configuration.get("available")
        and active_adapters
        and not has_gateway
    ):

        findings.append({
            "name": "Default IPv4 gateway not detected",
            "severity": "medium",
            "message": (
                "Windows returned no usable default IPv4 route."
            ),
            "recommendation": (
                "Check DHCP configuration and default route settings."
            )
        })

    if not configuration.get("available"):

        findings.append({
            "name": "Network configuration unavailable",
            "severity": "low",
            "message": (
                configuration.get("error")
                or "Windows network configuration could not be read."
            ),
            "recommendation": (
                "Check PowerShell availability and Windows "
                "network configuration permissions."
            )
        })

    if not dns["success"]:

        findings.append({
            "name": "DNS resolution failed",
            "severity": "high",
            "message": dns["message"],
            "recommendation": (
                "Check configured DNS servers, DNS reachability "
                "and network configuration."
            )
        })

    if gateway_test is None:

        if has_gateway:

            findings.append({
                "name": "Gateway ping unavailable",
                "severity": "low",
                "message": (
                    "A gateway was detected, but its ping test "
                    "was unavailable."
                ),
                "recommendation": (
                    "Check the gateway test execution result."
                )
            })

    elif not gateway_test["command_completed"]:

        findings.append({
            "name": "Gateway ping test could not execute",
            "severity": "low",
            "message": "The gateway ping command did not complete.",
            "recommendation": (
                "Check Windows ping availability and execution errors."
            )
        })

    elif gateway_test["packets_received"] == 0:

        findings.append({
            "name": "Gateway did not respond to ping",
            "severity": "medium",
            "message": (
                "No ICMP reply was received. The gateway "
                "may block ICMP requests."
            ),
            "recommendation": (
                "Verify the gateway address and test connectivity "
                "using other approved network methods."
            )
        })

    elif gateway_test["packet_loss_percent"] > 0:

        findings.append({
            "name": "Gateway packet loss detected",
            "severity": "medium",
            "message": (
                f'{gateway_test["packet_loss_percent"]}% packet loss '
                "was observed during this short test."
            ),
            "recommendation": (
                "Repeat the test and investigate wireless signal "
                "quality or local network congestion."
            )
        })

    if not public_ping["command_completed"]:

        findings.append({
            "name": "Public IP ping test unavailable",
            "severity": "low",
            "message": "The public ping command did not complete.",
            "recommendation": "Check Windows ping availability."
        })

    elif not public_ping["ping_success"]:

        findings.append({
            "name": "Public IP did not respond to ping",
            "severity": "low",
            "message": (
                "The public IP test target did not respond. "
                "This does not establish an internet outage."
            ),
            "recommendation": (
                "Compare this result with DNS and HTTPS connectivity. "
                "ICMP traffic may be filtered."
            )
        })

    elif public_ping["packet_loss_percent"] > 0:

        findings.append({
            "name": "Public ping packet loss detected",
            "severity": "medium",
            "message": (
                f'{public_ping["packet_loss_percent"]}% packet loss '
                "was observed."
            ),
            "recommendation": (
                "Repeat the test at different times and compare "
                "latency and packet loss."
            )
        })

    if not https["success"]:

        findings.append({
            "name": "HTTPS connectivity test failed",
            "severity": "high",
            "message": https["message"],
            "recommendation": (
                "Check DNS, proxy settings, certificate validation, "
                "firewall rules and access to the test endpoint."
            )
        })

    return findings

# --------------------------------------------------
# 8. MAIN NETWORK DIAGNOSTIC ENGINE
# --------------------------------------------------


def determine_network_status(findings):
    """
    Determine overall network health from finding severity.

    high   -> critical
    medium -> warning
    low    -> normal
    none   -> normal
    """

    severities = {
        finding.get("severity")
        for finding in findings
    }

    if "high" in severities:
        return "critical"

    if "medium" in severities:
        return "warning"

    return "normal"


def run_network_diagnostic():

    adapters = get_network_adapters()

    configuration = get_windows_ip_configuration()

    gateways = configuration.get("default_gateways", [])

    gateway = None
    gateway_interface = None

    for route in gateways:

        next_hop = route.get("NextHop")

        if (
            isinstance(next_hop, str)
            and next_hop.strip()
            and next_hop != "0.0.0.0"
        ):

            gateway = next_hop.strip()
            gateway_interface = route.get("InterfaceAlias")
            break

    dns = test_dns_resolution()

    gateway_test = (
        ping_host(gateway)
        if gateway
        else None
    )

    public_ping = ping_host(PING_TEST_IP)

    https = test_https_connectivity()

    findings = generate_network_findings(
        adapters,
        configuration,
        dns,
        gateway_test,
        public_ping,
        https
    )

    return {
        "diagnostic_id": str(uuid.uuid4()),

        "category": "Network Diagnostics",

        "timestamp": datetime.now(timezone.utc).isoformat(),

        "adapters": adapters,

        "ip_configuration": configuration,

        "detected_default_gateway": gateway,

        "gateway_interface": gateway_interface,

        "tests": {
            "dns_resolution": dns,
            "gateway_ping": gateway_test,
            "public_ip_ping": public_ping,
            "https_connectivity": https
        },

        "findings": findings,

        "overall_status": determine_network_status(findings),

        "limitations": [
            "ICMP ping may be blocked by firewalls.",
            "A successful external test does not guarantee all websites are reachable.",
            "DNS timing includes local resolver and network delays.",
            "Adapter status does not guarantee internet connectivity.",
            "Unavailable configuration is distinguished from confirmed failure.",
            "HTTPS certificate verification remains enabled."
        ]
    }


    