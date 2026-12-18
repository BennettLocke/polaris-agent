import tempfile
import unittest
from pathlib import Path

from console import create_app

A, B, C = "a" * 40, "b" * 40, "c" * 40
S = "1234abcd"


class UpdateTests(unittest.TestCase):
    def setUp(self):
        f = tempfile.TemporaryDirectory()
        self.addCleanup(f.cleanup)
        app = create_app(str(Path(f.name) / "cloud.db"), lambda c: 2 if c == "ok" else None)
        self.cl = app.test_client()
        self.cl.set_cookie("session", "ok")
        code = self.admin("codes", {}).json["code"]
        token = self.device("pair", {"code": code}).json["token"]
        self.auth = {"Authorization": "Bearer " + token}
        self.agent = {"active": A, "previous": "", "job": "", "phase": "idle", "reason": ""}
        app.config["RELEASES"] = lambda: {
            b: {
                "version": v,
                "build": b,
                "sha256": "1" * 64,
                "size": 123,
                "schema": 2,
                "signature": "sig",
            }
            for b, v in [(A, "0.4.0"), (B, "0.5.0"), (C, "0.3.0")]
        }
        self.device("updates", self.agent)

    def admin(self, path, data):
        return self.cl.post(
            "/api/polaris/" + path,
            json=data,
            headers={"X-Polaris-Admin": "1", "Origin": "https://ai.513sjbz.com"},
        )

    def device(self, path, data):
        return self.cl.post(
            "/api/polaris-agent/" + path,
            json={**data, "station": S},
            headers=getattr(self, "auth", {}),
        )

    def test_control(self):
        req = {"station": S, "active": A, "target": B, "action": "update"}
        for patch in ({"target": C}, {"active": B}, {"action": "rollback"}, {"cmd": "x"}):
            self.assertIn(self.admin("deploy", {**req, **patch}).status_code, (400, 409))
        r = self.admin("deploy", req)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.admin("deploy", req).status_code, 409)
        job = r.json["job"]
        d = self.device("updates", self.agent).json
        self.assertEqual(d["command"]["job"], job)
        self.assertEqual(d["command"]["manifest"]["build"], B)
        report = {**self.agent, "active": B, "previous": A, "job": job, "phase": "done"}
        for _ in range(2):
            self.assertIsNone(self.device("updates", report).json["command"])
        self.assertEqual(
            self.admin(
                "deploy", {"station": S, "active": B, "target": A, "action": "rollback"}
            ).status_code,
            200,
        )
        self.admin("revoke", {"station": S})
        self.assertEqual(self.device("updates", report).status_code, 401)

    def test_cancel_and_block_wrong_direction(self):
        self.device("updates", {**self.agent, "previous": B})
        request = {"station": S, "active": A, "target": B, "action": "update"}
        self.assertEqual(self.admin("deploy", dict(request, action="rollback")).status_code, 409)
        job = self.admin("deploy", request).json["job"]
        self.assertEqual(self.admin("cancel-deploy", {"station": S, "job": job}).status_code, 200)
        self.assertIsNone(self.device("updates", self.agent).json["command"])
        self.assertEqual(self.device("package", {"job": job}).status_code, 409)
        listing = self.cl.get("/api/polaris/releases").json
        self.assertEqual(listing["history"][0]["reason"], "cancelled")
        self.assertEqual(listing["stations"][0]["busy"], "")

    def test_recheck_before_stop(self):
        request = {"station": S, "active": A, "target": B, "action": "update"}
        job = self.admin("deploy", request).json["job"]
        self.device("updates", self.agent)
        self.cl.application.config["RELEASES"] = dict
        result = self.device("updates", dict(self.agent, job=job, phase="verified"))
        self.assertEqual(result.status_code, 409)

    def test_access(self):
        self.cl.set_cookie("session", "employee")
        self.assertEqual(self.cl.get("/api/polaris/releases").status_code, 403)
        self.assertEqual(self.admin("deploy", {"station": S}).status_code, 403)
        self.auth = {}
        self.assertEqual(self.device("updates", self.agent).status_code, 401)
        self.assertEqual(self.device("package", {"job": "a" * 32}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
