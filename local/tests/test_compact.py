from app.diagnostics import printer, windows_storage
def test_missing_printer_status():
    for status in (None, "", -1, "invalid"):
        assert printer.decode_printer_status(status)==["unknown"]
    assert printer.decode_printer_status(0)==["normal"]

def test_missing_printer_flagged():
    result=printer.generate_printer_findings([{"Name":"Sample"}],[],[],[],[],[])
    assert any(x.get("id")=="printer_unknown_Sample" for x in result)

def test_slow_disk_query(monkeypatch):
    def timeout(command,timeout):
        assert "Get-PhysicalDisk" in command and timeout==25
        return {"success":False,"error":"PowerShell command timed out."}
    monkeypatch.setattr(windows_storage,"run_powershell",timeout)
    result=windows_storage.get_physical_disk_health()
    assert not result["available"] and result["disks"]==[] and "timed out" in result["error"]
