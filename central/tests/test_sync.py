from tests import test_central
import json
import unittest
from uuid import uuid4
from types import SimpleNamespace
from app.sync import identify,sync_once
from app.main import app


class SyncTests(unittest.TestCase):
    setUp = test_central.CentralTests.setUp
    start = test_central.CentralTests.start
    get = test_central.CentralTests.get

    def setup_folder(self):
        self.start()
        self.folder = self.path.parent / "unified"
        self.folder.mkdir()
        self.identity = identify(self.path)

    def scan(self):
        return sync_once(app, self.folder, self.identity)

    def create(self,category):
        key=str(uuid4())
        data=dict(report_id=key,category=category,overall_status="warning",timestamp="2026-12-26T12:00:00+05:30",findings=[{}],diagnostic_data={})
        (self.folder/(key+".json")).write_text(json.dumps(data))
        return key

    def test_repeat_import(self):
        self.setup_folder()
        for kind in ("pc_health","network","printer","windows_storage"):
            key=self.create(kind)
        self.scan()
        self.scan()
        result=self.get("/api/overview")
        self.assertEqual(result["counts"],{"warning":4})
        self.assertEqual(len(result["devices"]),1)
        self.assertEqual(self.get("/api/reports/"+key)["category"],"windows_storage")
        self.assertEqual(identify(self.path),self.identity)

    def test_invalid_report_and_new_file(self):
        self.setup_folder()
        (self.folder/"bad.json").write_text("{")
        self.assertIn("1 unreadable",self.scan())
        self.create("network")
        self.scan()
        self.assertEqual(len(self.get("/api/overview")["reports"]),1)
