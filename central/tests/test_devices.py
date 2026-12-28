from app.main import app
import http.client
import json
import sqlite3
import unittest
from contextlib import closing
from uuid import uuid4
from tests import test_central


class DeviceTests(unittest.TestCase):
    setUp = test_central.CentralTests.setUp
    start = test_central.CentralTests.start
    get = test_central.CentralTests.get

    def send(self, suffix, data=None, code=200, method="POST", origin=None):
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)) as c:
            headers = {"Content-Type": "application/json", "Authorization":"Bearer "+app.state.access_key}
            if origin:
                headers["Origin"] = origin
            c.request(method, "/api/devices" + suffix, json.dumps(data), headers)
            r = c.getresponse()
            self.assertEqual(r.status, code)
            return json.loads(r.read())

    def sample(self):
        return dict(device_id=str(uuid4()), hostname="PC-1", os_name="Windows 11")

    def test_repeat_and_rename(self):
        self.start()
        data = self.sample()
        first = self.send("/register", data)
        second = self.send("/register", dict(data, hostname="PC-2"))
        self.assertEqual(first["registered_at"], second["registered_at"])
        self.assertEqual(self.get("/api/devices")["total"], 1)
        self.assertEqual(self.get("/api/devices/" + data["device_id"])["hostname"], "PC-2")

    def test_management(self):
        self.start()
        data = self.sample()
        self.send("/register", data)
        url = "/" + data["device_id"]
        self.send(url, dict(enabled=False, label="Office"), method="PATCH")
        self.send(url+"/heartbeat", code=403)
        self.send("/register", data, 403)
        self.send(url, dict(enabled=True), method="PATCH")
        self.assertEqual(self.send(url+"/heartbeat")["label"], "Office")

    def test_invalid(self):
        self.start()
        self.send("/register", dict(self.sample(), hostname=" "), 422)
        self.send("/register", dict(self.sample(), device_id="bad"), 422)
        self.send("/register", self.sample(), 403, origin="https://example.com")
        self.get("/api/devices/"+str(uuid4()), 404)

    def test_pagination(self):
        self.start()
        for _ in range(2):
            self.send("/register", self.sample())
        result = self.get("/api/devices?offset=1&limit=1")
        self.assertEqual((result["total"], len(result["devices"])), (2, 1))

    def test_upgrade(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE central_metadata(id INTEGER PRIMARY KEY, schema_version INTEGER, created_at TEXT)")
            db.execute("INSERT INTO central_metadata VALUES(1,1,'original')")
        self.start()
        self.send("/register", self.sample())
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT created_at FROM central_metadata").fetchone()[0], "original")
