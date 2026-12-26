from app.services import report_service as service
from app import report_pdf
import pytest
import json


@pytest.mark.parametrize("module",service.MODULES)
def test_pair(module,monkeypatch,tmp_path):
    monkeypatch.setattr(service,"UNIFIED_REPORTS_DIR",tmp_path/"unified")
    result=service.generate_and_save_report(module,{"findings":[],"overall_status":"normal"})
    assert result["pdf_saved"]
    pdf=tmp_path/"pdf"/(result["report_id"]+".pdf")
    assert pdf.read_bytes().startswith(b"%PDF")
    assert json.loads((tmp_path/"unified"/result["filename"]).read_text())["report_id"]==result["report_id"]


def test_pdf_failure_preserves_snapshot(monkeypatch,tmp_path):
    monkeypatch.setattr(service,"UNIFIED_REPORTS_DIR",tmp_path/"unified")
    def failed(*args):
        raise PermissionError
    monkeypatch.setattr(report_pdf,"save_pdf",failed)
    result=service.generate_and_save_report("network",{})
    assert not result["pdf_saved"]
    assert (tmp_path/"unified"/result["filename"]).exists()
