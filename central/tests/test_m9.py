from contextlib import closing
import http.client
import json
import unittest
from unittest.mock import patch
from uuid import uuid4
from tests import test_central
from app.main import app
from app.sync import identify, sync_once


class PolicyTests(unittest.TestCase):
    setUp = test_central.CentralTests.setUp
    start = test_central.CentralTests.start
    get = test_central.CentralTests.get

    def call(self, path, headers=None, method="GET"):
        with closing(http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)) as c:
            c.request(method,path,headers=headers or {})
            r=c.getresponse()
            self.assertEqual(r.getheader("Cache-Control"),"no-store")
            return r.status, json.loads(r.read())

    def test_one_time_launch(self):
        self.start()
        with patch.object(app.state,"launch",str(uuid4())):
            hdr={"X-Witda-Launch":app.state.launch}
            self.assertEqual(self.call("/session",{},"POST")[0],403)
            code,result=self.call("/session",hdr,"POST")
            self.assertEqual(code,200)
            self.assertEqual(self.call("/session",hdr,"POST")[0],403)
            self.assertEqual(self.call("/api/overview",{"Authorization":"Bearer "+result["access"]})[0],200)

    def test_private_routes(self):
        self.start()
        for route in ("/api/devices","/api/overview","/api/reports/"+str(uuid4())+"/pdf"):
            self.assertEqual(self.call(route)[0],401)
        self.assertEqual(self.call("/api/devices/register",{},"POST")[0],401)
        self.assertEqual(self.call("/api/health")[0],200)

    def test_multi_batch_and_id_check(self):
        self.start()
        folder=self.path.parent/"unified"
        folder.mkdir()
        for i in range(105):
            key=str(uuid4())
            report=dict(report_id=key,category="network",diagnostic_data={},timestamp="2026-12-26T08:00:00Z")
            (folder/(key+".json")).write_text(json.dumps(report))
        (folder/(str(uuid4())+".json")).write_text(json.dumps(report))
        for _ in range(2):
            self.assertIn("1 unreadable",sync_once(app,folder,identify(self.path)))
            self.assertEqual(self.get("/api/overview")["counts"],{"unknown":105})
