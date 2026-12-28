
from concurrent.futures import ThreadPoolExecutor
import ipaddress
from queue import Queue, Empty
from threading import Lock, Thread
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
HTTPS_TEST_URL = "https://www.google.com/generate_204"
_DNS_QUERY_LOCK = Lock()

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
            encoding="utf-8" if str(arguments[0]).lower() == "powershell.exe" else None,
            errors="replace",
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
            "success": None,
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
    $ErrorActionPreference = 'Stop'
    $interfaces = @{}
    Get-NetIPInterface -AddressFamily IPv4 -ErrorAction Stop | ForEach-Object {
        $interfaces[[int]$_.InterfaceIndex] = $_
    }
    $routes = @(
        Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction Stop |
        Where-Object { $interfaces.ContainsKey([int]$_.InterfaceIndex) -and
                       $interfaces[[int]$_.InterfaceIndex].ConnectionState -eq 'Connected' } |
        Select-Object InterfaceAlias, InterfaceIndex, NextHop, RouteMetric,
            @{Name='InterfaceMetric';Expression={$interfaces[[int]$_.InterfaceIndex].InterfaceMetric}} |
        Sort-Object @{Expression={[int]$_.RouteMetric + [int]$_.InterfaceMetric}}, InterfaceIndex |
        Select-Object -First 10
    )

    $dns = @(
        Get-DnsClientServerAddress -AddressFamily IPv4 `
            -ErrorAction Stop |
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
            '[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); ' + command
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

        if not isinstance(gateways, list) or any(not isinstance(row, dict) for row in gateways):
            raise ValueError("Unexpected route format.")
        if not isinstance(dns_servers, list) or any(not isinstance(row, dict) for row in dns_servers):
            raise ValueError("Unexpected DNS server format.")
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
        # Windows also prints "Reply from" for destination-unreachable errors.
        # An IPv4 echo reply includes a numeric TTL; unreachable messages do not.
        replies = len(re.findall(r"\bTTL\s*=\s*\d+", output, re.IGNORECASE))
    else:
        replies = len(
            re.findall(r"bytes from", output, re.IGNORECASE)
        )

    completed = result["returncode"] is not None
    replies = min(count, replies)
    loss_percent = round(((count - replies) / count) * 100, 1) if completed else None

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
        "packets_sent": count if completed else None,
        "packets_received": replies if completed else None,
        "packet_loss_percent": loss_percent,
        "average_latency_ms": (
            round(sum(latencies) / len(latencies), 2)
            if latencies else None
        ),
        "command_completed": completed,
        "ping_success": replies > 0 if completed else None,
        "raw_summary": output[-1200:]
    }

# --------------------------------------------------
# 5. DNS RESOLUTION TEST
# --------------------------------------------------

def test_dns_resolution():
    """Bound UI wait without multiplying stuck OS resolver threads."""
    start = time.perf_counter()
    def response(success, message, addresses=()):
        return {
            "success": success, "hostname": DNS_TEST_HOST,
            "resolved_addresses": list(addresses)[:5],
            "response_time_ms": round((time.perf_counter() - start) * 1000, 2),
            "message": message,
        }
    if not _DNS_QUERY_LOCK.acquire(blocking=False):
        return response(None, "Previous OS DNS query still running; retry later.")
    results = Queue(maxsize=1)
    def resolve():
        try:
            rows = socket.getaddrinfo(DNS_TEST_HOST, 443, type=socket.SOCK_STREAM)
            addresses = sorted({row[4][0] for row in rows})
            results.put(response(bool(addresses), "DNS resolution successful." if addresses else "No DNS addresses returned.", addresses))
        except socket.gaierror as exc:
            results.put(response(False, f"DNS resolution failed: {exc}"))
        except Exception as exc:
            results.put(response(None, f"DNS check unavailable: {exc}"))
        finally:
            _DNS_QUERY_LOCK.release()
    try:
        Thread(target=resolve, daemon=True, name="witda-dns-check").start()
    except Exception:
        _DNS_QUERY_LOCK.release()
        return response(None, "Could not start DNS check.")
    try:
        return results.get(timeout=8)
    except Empty:
        return response(None, "DNS check exceeded the wait limit; actual resolution outcome unknown.")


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
                "curl.exe" if platform.system() == "Windows" else "curl",
                "--silent",
                "--show-error",
                "--location",
                "--connect-timeout", "5",
                "--max-time", "10",
                "--output", "NUL" if platform.system() == "Windows" else "/dev/null",
                "--write-out", "%{http_code}|%{time_total}",
                HTTPS_TEST_URL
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
            "success": None,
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

    def usable_ipv4(entry):
        try:
            address = ipaddress.IPv4Address(entry.get("address") if isinstance(entry, dict) else entry)
            return not (address.is_loopback or address.is_unspecified or address.is_link_local)
        except (ValueError, TypeError):
            return False
    active_adapters = [
        adapter for adapter in adapters
        if adapter.get("is_up") is True
        and any(usable_ipv4(ip) for ip in adapter.get("ipv4", []))
    ]

    if not active_adapters:

        findings.append({
            "name": "No active IPv4 network adapter detected",
            "severity": "medium",
            "message": (
                "No active adapter with a usable non-loopback, non-link-local IPv4 address was detected. "
                "IPv6-only connectivity may still work."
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

    if dns.get("success") is None:
        findings.append({"name": "DNS check unavailable", "severity": "medium",
                         "message": dns.get("message", "No DNS result."),
                         "recommendation": "Retry the DNS check once the system resolver responds."})
    elif dns["success"] is False:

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

    if https.get("success") is None:
        findings.append({"name": "HTTPS check unavailable", "severity": "medium",
                         "message": https.get("message", "No HTTPS result."),
                         "recommendation": "Check curl availability and rerun diagnostics."})
    elif https["success"] is False:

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

    with ThreadPoolExecutor(max_workers=4) as executor:
        configuration_future = executor.submit(get_windows_ip_configuration)
        dns_future = executor.submit(test_dns_resolution)
        public_future = executor.submit(ping_host, PING_TEST_IP)
        https_future = executor.submit(test_https_connectivity)
        adapters = get_network_adapters()
        configuration = configuration_future.result()
        gateways = configuration.get("default_gateways", [])
        gateway = None
        gateway_interface = None
        for route in gateways:
            try:
                address = ipaddress.IPv4Address(route.get("NextHop"))
            except (ValueError, TypeError):
                continue
            if address.is_unspecified or address.is_loopback:
                continue
            gateway = str(address)
            gateway_interface = route.get("InterfaceAlias")
            break
        gateway_future = executor.submit(ping_host, gateway) if gateway else None
        dns = dns_future.result()
        public_ping = public_future.result()
        https = https_future.result()
        gateway_test = gateway_future.result() if gateway_future else None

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

        "overall_status": (
            "unknown" if determine_network_status(findings) == "normal" and (
                not configuration.get("available") or not public_ping.get("command_completed")
                or (gateway_test is not None and not gateway_test.get("command_completed"))
            ) else determine_network_status(findings)
        ),

        "limitations": [
            "ICMP ping may be blocked by firewalls.",
            "A successful external test does not guarantee all websites are reachable.",
            "DNS timing includes local resolver and network delays.",
            "Adapter status does not guarantee internet connectivity.",
            "Unavailable configuration is distinguished from confirmed failure.",
            "HTTPS certificate verification remains enabled."
        ]
    }


    