import json
import uuid
import http.client
import socket
import threading
import time
from contextlib import closing
from unittest.mock import patch
import uvicorn
from app.services import history_service as history
from app.main import app


def test_summary_cache_and_removal(monkeypatch,tmp_path):
    monkeypatch.setattr(history,"UNIFIED_REPORTS_DIR",tmp_path)
    key=str(uuid.uuid4())
    file=tmp_path/(key+".json")
    data=dict(report_id=key,category="printer",diagnostic_data={},timestamp="2026-12-26T08:00:00Z")
    file.write_text(json.dumps(data))
    with patch.object(history,"_read",wraps=history._read) as reader:
        assert history.list_reports()["total"]==1
        history.list_reports()
        assert reader.call_count==1
        file.write_text(json.dumps(dict(data,overall_status="critical")))
        assert history.list_reports()["summary"]["counts"]["critical"]==1
        file.unlink()
        assert history.list_reports()["total"]==0


def test_unusable_reports_skipped(monkeypatch,tmp_path):
    monkeypatch.setattr(history,"UNIFIED_REPORTS_DIR",tmp_path)
    for text in ["{","[]",json.dumps({"report_id":str(uuid.uuid4())})]:
        (tmp_path/(str(uuid.uuid4())+".json")).write_text(text)
    result=history.list_reports()
    assert result["total"]==0 and result["skipped"]==3


def test_loopback_policy():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error"))
        worker=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        worker.start()
        try:
            deadline=time.monotonic()+10
            while not server.started and time.monotonic()<deadline:
                time.sleep(.05)
            assert server.started
            for headers,status in [({},200),({"Origin":f"http://127.0.0.1:{port}"},200),
                                   ({"Host":"other.invalid"},403),({"Origin":"null"},403),
                                   ({"Origin":"https://example.com"},403),({"Sec-Fetch-Site":"same-site"},403)]:
                with closing(http.client.HTTPConnection("127.0.0.1",port,timeout=4)) as c:
                    c.request("GET","/api/health",headers=headers)
                    r=c.getresponse()
                    assert r.status==status
                    assert r.getheader("Cache-Control")=="no-store"
                    assert r.getheader("X-Frame-Options")=="DENY"
                    r.read()
        finally:
            server.should_exit=True
            worker.join(5)
