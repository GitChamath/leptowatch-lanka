import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lw import config, server, store  # noqa: E402


class _FakeSocket:
    def __init__(self, raw_request):
        self._r = io.BytesIO(raw_request)
        self._w = io.BytesIO()

    def makefile(self, mode, *args, **kwargs):
        return self._r if "r" in mode else self._w

    def sendall(self, b):
        self._w.write(b)


class ServerSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite"
        with store.connect(self.db_path):
            pass
        self.patches = [
            mock.patch.object(config, "DB_PATH", self.db_path),
            mock.patch.object(server, "_state", {"data": {"last_case_report": "2026-09-27"}, "runs": [], "districts": {}}),
            mock.patch.object(server, "_weekly", {"districts": {"Colombo": {"1": {"cases_normal": 30.0}}}}),
            mock.patch.object(server, "load_state", lambda: None),
            mock.patch.object(server, "load_weekly", lambda: server._weekly),
            mock.patch.object(server, "rebuild", lambda: None),
            mock.patch.object(server, "rebuild_weekly", lambda: None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def _req(self, path, method="GET", body=None, headers=None):
        hdrs = dict(headers or {})
        payload = body.encode("utf-8") if body is not None else b""
        if body is not None:
            hdrs.setdefault("Content-Length", str(len(payload)))
        head = f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n" + "".join(
            f"{k}: {v}\r\n" for k, v in hdrs.items()
        ) + "\r\n"
        sock = _FakeSocket(head.encode("utf-8") + payload)
        server.Handler(sock, ("127.0.0.1", 12345), mock.MagicMock())
        raw_resp = sock._w.getvalue()
        raw_head, raw_body = raw_resp.split(b"\r\n\r\n", 1)
        lines = raw_head.decode("utf-8").split("\r\n")
        status = int(lines[0].split()[1])
        resp_hdrs = dict(line.split(": ", 1) for line in lines[1:] if ": " in line)
        return status, resp_hdrs, json.loads(raw_body.decode("utf-8"))

    def test_security_headers_and_status_auth_flag(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LW_OFFICER_TOKEN", None)
            os.environ.pop("LW_OFFICER_TOKENS", None)
            code, hdrs, body = self._req("/api/status")
            self.assertEqual(code, 200)
            self.assertFalse(body["auth_required"])
            self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(hdrs.get("X-Frame-Options"), "SAMEORIGIN")

        with mock.patch.dict(os.environ, {"LW_OFFICER_TOKEN": "tok123"}):
            code, _, body = self._req("/api/status")
            self.assertEqual(code, 200)
            self.assertTrue(body["auth_required"])

    def test_open_local_mode_writes_audit_log(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LW_OFFICER_TOKEN", None)
            os.environ.pop("LW_OFFICER_TOKENS", None)
            code, _, body = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,42")
            self.assertEqual(code, 200)
            self.assertEqual(body["saved"], 1)
            code, _, body = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,45")
            self.assertEqual(code, 200)
        con = sqlite3.connect(self.db_path)
        rows = con.execute("SELECT district, period, cases, previous_cases, actor FROM officer_audit ORDER BY id").fetchall()
        con.close()
        self.assertEqual(rows, [("Colombo", "2026-11-28", 42, None, "local"),
                                ("Colombo", "2026-11-28", 45, 42, "local")])

    def test_token_auth_and_district_scoping(self):
        with mock.patch.dict(os.environ, {"LW_OFFICER_TOKENS": "t_col:moh_col@Colombo,t_adm:admin"}):
            code, _, body = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,25")
            self.assertEqual(code, 401)
            self.assertTrue(body["auth_required"])

            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,25",
                                   headers={"Authorization": "Bearer wrong"})
            self.assertEqual(code, 403)

            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Gampaha,2026-11-28,25",
                                   headers={"Authorization": "Bearer t_col"})
            self.assertEqual(code, 403)

            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,25",
                                   headers={"X-Officer-Token": "t_col"})
            self.assertEqual(code, 200)

    def test_plausibility_guard_and_outlier_confirmation(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LW_OFFICER_TOKEN", None)
            os.environ.pop("LW_OFFICER_TOKENS", None)
            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,20000")
            self.assertEqual(code, 400)

            code, _, body = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,300")
            self.assertEqual(code, 422)
            self.assertTrue(body["requires_confirm"])

            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,300",
                                   headers={"X-Confirm-Outlier": "1"})
            self.assertEqual(code, 200)

    def test_non_loopback_requires_token(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LW_OFFICER_TOKEN", None)
            os.environ.pop("LW_OFFICER_TOKENS", None)
            with self.assertRaises(RuntimeError):
                server.serve(port=0, host="0.0.0.0")

    def test_audit_endpoint_respects_auth_and_scoping(self):
        with mock.patch.dict(os.environ, {"LW_OFFICER_TOKENS": "t_col:moh_col@Colombo,t_adm:admin"}):
            code, _, _ = self._req("/api/weekly_cases", method="POST", body="Colombo,2026-11-28,25",
                                   headers={"X-Officer-Token": "t_col"})
            self.assertEqual(code, 200)
            code, _, _ = self._req("/api/audit")
            self.assertEqual(code, 401)
            code, _, body = self._req("/api/audit", headers={"X-Officer-Token": "t_col"})
            self.assertEqual(code, 200)
            self.assertEqual(len(body["entries"]), 1)
            self.assertEqual(body["entries"][0]["district"], "Colombo")


if __name__ == "__main__":
    unittest.main()
