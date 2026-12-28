from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace
import pytest

from app.diagnostics import pc_health, network, printer, windows_storage
from app import main
from app.report_pdf import metrics


def test_ping_unreachable_is_not_an_echo_reply(monkeypatch):
    monkeypatch.setattr(network.platform, "system", lambda: "Windows")
    monkeypatch.setattr(network, "run_command", lambda *a, **kw:
        {"stdout":"Reply from 192.0.2.2: Destination host unreachable.\nReply from 192.0.2.2: bytes=32 time=2ms TTL=64",
         "returncode":0})
    result=network.ping_host("192.0.2.3")
    assert result["packets_received"]==1 and result["packet_loss_percent"]==75


def test_ping_missing_command_is_unknown(monkeypatch):
    monkeypatch.setattr(network, "run_command", lambda *a, **kw: {"stdout":"","returncode":None})
    result=network.ping_host("192.0.2.3")
    assert result["ping_success"] is None and result["packet_loss_percent"] is None
    assert not result["command_completed"]


def test_network_parallel_queries(monkeypatch):
    barrier=Barrier(4, timeout=3)
    def query(result):
        barrier.wait()
        return result
    monkeypatch.setattr(network,"get_network_adapters",lambda:[{"name":"Wi-Fi","is_up":True,"ipv4":[{"address":"192.0.2.2"}]}])
    monkeypatch.setattr(network,"get_windows_ip_configuration",lambda:query({"available":True,"default_gateways":[]}))
    monkeypatch.setattr(network,"test_dns_resolution",lambda:query({"success":True,"message":"ok"}))
    monkeypatch.setattr(network,"ping_host",lambda host:query({"command_completed":True,"ping_success":True,"packets_received":4,"packet_loss_percent":0}))
    monkeypatch.setattr(network,"test_https_connectivity",lambda:query({"success":True,"message":"ok"}))
    result=network.run_network_diagnostic()
    assert result["tests"]["dns_resolution"]["success"]


def test_network_loopback_is_not_active_ipv4():
    findings=network.generate_network_findings(
        [{"name":"Loopback","is_up":True,"ipv4":[{"address":"127.0.0.1"}]}],
        {"available":False,"default_gateways":[]},
        {"success":None,"message":"Unavailable"},None,{"command_completed":False,"ping_success":None},
        {"success":None,"message":"Unavailable"})
    names={f["name"] for f in findings}
    assert "No active IPv4 network adapter detected" in names
    assert "DNS check unavailable" in names and "HTTPS check unavailable" in names
    assert not any(f["severity"]=="high" for f in findings)


def test_dns_stalled_query_does_not_spawn_another(monkeypatch):
    assert network._DNS_QUERY_LOCK.acquire(blocking=False)
    try:
        assert network.test_dns_resolution()["success"] is None
    finally:
        network._DNS_QUERY_LOCK.release()


def test_powershell_shape_rejected(monkeypatch):
    monkeypatch.setattr(printer.subprocess, "run",lambda *a,**kw:SimpleNamespace(returncode=0,stdout='[1,2]',stderr=''))
    assert printer.run_powershell_json("test")["available"] is False


def test_printer_parallel_queries(monkeypatch):
    barrier=Barrier(3,timeout=3)
    def query():
        barrier.wait()
        return {"available":True,"data":[],"error":None}
    for name in ("get_printer_inventory","get_windows_printer_details","get_printer_drivers",
                 "get_printer_ports","get_print_spooler_status","get_print_jobs"):
        monkeypatch.setattr(printer,name,query)
    assert printer.run_printer_diagnostic()["summary"]["printer_count"]==0


def test_unavailable_inventory_does_not_claim_missing_driver_or_port():
    avail={"drivers":{"available":False},"ports":{"available":False}}
    findings=printer.generate_printer_findings([{"Name":"Test","PrinterStatus":0,"DriverName":"test","PortName":"USB1"}],
                                             [],[],[],[{"State":"Running"}],[],avail)
    ids={f["id"] for f in findings}
    assert not any("driver_unlisted" in i or "port_missing" in i for i in ids)
    assert "printer_query_drivers" in ids


def test_printer_attention_flags_become_findings():
    findings=printer.generate_printer_findings([{"Name":"Test","PrinterStatus":8,"DriverName":"D","PortName":"P"}],[],
                                             [{"Name":"D"}],[{"Name":"P"}],[{"State":"Running"}],[])
    assert any(f["id"]=="printer_attention_Test" for f in findings)
    assert printer.determine_printer_status(findings)=="warning"


def test_disk_unavailable_warning():
    findings=windows_storage.generate_windows_storage_findings({"is_windows":True},{"available":True,"partitions":[{"free_percent":50}]},
        {"available":False,"error":"Timed out","disks":[]})
    assert windows_storage.determine_windows_storage_status(findings)=="warning"
    assert any(f["name"]=="Physical disk health unavailable" for f in findings)


def test_pc_health_critical_storage(monkeypatch):
    monkeypatch.setattr(pc_health,"get_disk_information",lambda:[{"device":"C:","free_percent":5}])
    monkeypatch.setattr(pc_health.psutil,"cpu_percent",lambda interval:5)
    monkeypatch.setattr(pc_health.psutil,"virtual_memory",lambda:SimpleNamespace(total=16,used=5,available=11,percent=30))
    assert pc_health.run_pc_health_diagnostic()["overall_status"]=="critical"
    assert pc_health.generate_findings(10,10,[])


def test_single_active_report_and_timing(monkeypatch):
    entered=Event()
    release=Event()
    def scan():
        entered.set()
        assert release.wait(3)
        return {"overall_status":"normal"}
    monkeypatch.setitem(main.DIAGNOSTIC_RUNNERS,"pc-health",scan)
    monkeypatch.setattr(main,"generate_and_save_report",lambda key,result:{"report":result})
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(main.create_module_report,"pc-health")
        assert entered.wait(2)
        try:
            with pytest.raises(main.HTTPException) as error:
                main.create_module_report("pc-health")
            assert error.value.status_code==409
        finally:
            release.set()
        result=future.result()
    assert result["report"]["duration_seconds"]>=0
    assert result["elapsed_seconds"]>=0


def test_pdf_missing_check_is_not_failed():
    rows=dict(metrics({"category":"network","diagnostic_data":{"tests":{"gateway_ping":{"command_completed":False,"ping_success":False}}}}))
    assert rows["Gateway"]=="Unavailable"


def test_windows_storage_does_not_report_zero_for_unknown_capacity(monkeypatch):
    monkeypatch.setattr(windows_storage.psutil,"disk_partitions",lambda all:[SimpleNamespace(device="C:",mountpoint="C:",fstype="NTFS",opts="rw")])
    monkeypatch.setattr(windows_storage.psutil,"disk_usage",lambda path:SimpleNamespace(total=0,used=0,free=0))
    assert windows_storage.get_storage_information()["partitions"][0]["free_percent"] is None
