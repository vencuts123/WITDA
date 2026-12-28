from types import SimpleNamespace
from uuid import uuid4
import json

from app.services import desktop_export as module


def fixture(monkeypatch, tmp_path, selected):
    key=str(uuid4())
    store=tmp_path/"reports"/"unified";store.mkdir(parents=True)
    report={"report_id":key,"module":"PC Health","category":"pc_health","timestamp":"2026-12-28T10:00:00+00:00",
            "diagnostic_data":{},"findings":[],"overall_status":"normal"}
    (store/(key+".json")).write_text(json.dumps(report),encoding="utf-8")
    monkeypatch.setattr(module,"UNIFIED_REPORTS_DIR",store)
    monkeypatch.setattr(module,"get_report_by_id",lambda rid:report if rid==key else None)
    calls=[]
    def dialog(*args,**kwargs):
        calls.append(kwargs)
        return selected
    bridge=module.DesktopExport("http://127.0.0.1:12345",30,dialog=dialog)
    bridge._attach(SimpleNamespace(get_current_url=lambda:"http://127.0.0.1:12345/?desktop=1#history"))
    return bridge,key,store,calls


def test_json_native_export(monkeypatch,tmp_path):
    target=tmp_path/"selected.json"
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,(str(target),))
    assert bridge.export_report(key,"json")=={"status":"saved","filename":target.name}
    assert target.read_bytes()==(store/(key+".json")).read_bytes()
    assert calls[0]["save_filename"].endswith(".json")


def test_pdf_native_export(monkeypatch,tmp_path):
    target=tmp_path/"selected.pdf"
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,str(target))
    assert bridge.export_report(key,"pdf")["status"]=="saved"
    assert target.read_bytes().startswith(b"%PDF-")
    assert target.read_bytes()==(store.parent/"pdf"/(key+".pdf")).read_bytes()


def test_cancel_does_not_write(monkeypatch,tmp_path):
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,None)
    assert bridge.export_report(key,"json")["status"]=="cancelled"
    assert len(list(store.glob("*.json")))==1


def test_reject_path_id_and_unknown_format(monkeypatch,tmp_path):
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,None)
    assert bridge.export_report("../data","json")["status"]=="error"
    assert bridge.export_report(key,"exe")["status"]=="error"
    assert not calls


def test_prevent_export_over_saved_report(monkeypatch,tmp_path):
    target=tmp_path/"reports"/"unified"/"other.json"
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,str(target))
    target.write_bytes(b"existing")
    assert bridge.export_report(key,"json")["status"]=="error"
    assert target.read_bytes()==b"existing"


def test_reject_wrong_origin(monkeypatch,tmp_path):
    target=tmp_path/"selected.json"
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,str(target))
    bridge._attach(SimpleNamespace(get_current_url=lambda:"https://example.com/"))
    assert bridge.export_report(key,"json")["status"]=="error"
    assert not target.exists() and not calls


def test_export_failure_keeps_old_report(monkeypatch,tmp_path):
    target=tmp_path/"selected.json"
    bridge,key,store,calls=fixture(monkeypatch,tmp_path,str(target))
    def fail(*args):
        raise PermissionError("denied")
    monkeypatch.setattr(module.os,"replace",fail)
    assert bridge.export_report(key,"json")["status"]=="error"
    assert not target.exists()
    assert (store/(key+".json")).exists()
