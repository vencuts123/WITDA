import http.client
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from unittest.mock import patch

import uvicorn

from app.config import HOST, database_path
from app.database import initialize
from app.main import app


class CentralTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Central test ")
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, WITDA_CENTRAL_DATA_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = database_path()

    def start(self):
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind((HOST, 0))
        self.port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=self.port,
                                               lifespan="on", log_level="critical"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(setattr, server, "should_exit", True)
        deadline = time.monotonic() + 10
        while thread.is_alive() and not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(server.started)

    def get(self, endpoint, code=200):
        with closing(http.client.HTTPConnection(HOST, self.port, timeout=5)) as conn:
            conn.request("GET", endpoint, headers={"Authorization":"Bearer "+app.state.access_key})
            response = conn.getresponse()
            self.assertEqual(response.status, code)
            body = response.read()
            return body if endpoint == "/docs" else json.loads(body)

    def test_health(self):
        self.start()
        self.assertEqual(HOST, "127.0.0.1")
        self.assertEqual(self.get("/")["application"], "WITDA Central")
        self.assertEqual(self.get("/api/health")["components"], dict(api="healthy", database="healthy"))

    def test_documentation(self):
        self.start()
        self.assertIn(b"SwaggerUIBundle", self.get("/docs"))
        self.assertIn("/api/health", self.get("/openapi.json")["paths"])

    def test_restart_preserves_metadata(self):
        initialize(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE central_metadata SET created_at='2026-01-01'")
        self.start()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM central_metadata").fetchall(),
                             [(1, 1, "2026-01-01")])

    def test_missing_database_and_recovery(self):
        self.start()
        moved = self.path.with_suffix(".backup")
        self.path.rename(moved)
        self.assertEqual(self.get("/api/health", 503)["status"], "degraded")
        self.assertFalse(self.path.exists())
        moved.rename(self.path)
        self.assertEqual(self.get("/api/health")["status"], "healthy")

    def test_reject_future_schema(self):
        initialize(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE central_metadata SET schema_version=99")
        with self.assertRaises(ValueError):
            initialize(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT schema_version FROM central_metadata").fetchone(), (99,))
