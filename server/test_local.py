"""Smoke-test the packaged server without credentials or external requests."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from .__main__ import create_app
from . import tvc_web as web


class LocalWorkspace(unittest.TestCase):
    def setUp(self):
        self.origin = "http://127.0.0.1:3041"
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(web, "APP", self.temp))
        self.enterContext(patch.dict(os.environ, {"OPENAI_OFFICIAL_API_KEY": ""}))
        self.client = self.enterContext(
            TestClient(create_app(), base_url=f"http://127.0.0.1:{web.PORT}")
        )

    def test_fresh_workspace(self):
        r = self.client.get("/tvc/health", headers={"Origin": self.origin})
        self.assertEqual(r.headers["access-control-allow-origin"], self.origin)
        self.assertEqual(r.json()["version"], "5.4T")
        self.assertEqual(self.client.get("/tvc/list").json(), [])

    def test_edition_options(self):
        self.assertIn(web.PORT, web.DIRECTOR_APPS)
        self.assertEqual(web.PORT in web.POOL_PORTS, False)
        self.assertEqual(web.PORT in web.CHOICE_PORTS, False)

    def test_new_project_without_key(self):
        r = self.client.post("/tvc/action", headers={"Origin": self.origin},
                             json={"action": "new", "text": "Test"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("OPENAI_OFFICIAL_API_KEY", r.json()["error"])
        self.assertFalse((self.temp / "runs").exists())

    def test_reject_external_origin_and_unexpected_host(self):
        self.assertEqual(self.client.post("/tvc/action", json={}).status_code, 403)
        for header in ({"Origin": "https://example.org"}, {"Host": "example.org"}):
            self.assertEqual(self.client.get("/tvc/list", headers=header).status_code, 403)

    def test_project_scoped_previews_and_revision_inputs(self):
        file = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        key = hashlib.sha256(file).hexdigest()
        cached = self.temp / "backend" / ".references" / key
        cached.parent.mkdir(parents=True)
        cached.write_bytes(file)
        project = "a" * 32
        root = web.root_for(project)
        root.mkdir(parents=True)
        state = {"status": "active", "boards": [{"cards": [{"key": key}]}]}
        (root / "state.json").write_text(json.dumps(state), encoding="utf8")
        response = self.client.get("/tvc/file", params={"id": project, "ref": key})
        self.assertEqual(response.content, file)
        self.assertEqual(response.headers["content-type"], "image/png")
        cached.write_bytes(b"changed")
        self.assertEqual(self.client.get("/tvc/file", params={"id": project, "ref": key}).status_code, 400)
        web.check_revision_assets(["data:image/png;base64," + base64.b64encode(file).decode()])
        with self.assertRaises(ValueError):
            web.check_revision_assets(["data:image/png;base64,YWJj"])
