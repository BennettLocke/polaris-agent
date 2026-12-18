import os
import tempfile
import unittest

from console import create_app


class WebTest(unittest.TestCase):
    def setUp(self):
        f = tempfile.TemporaryDirectory()
        self.addCleanup(f.cleanup)
        self.app = create_app(
            os.path.join(f.name, "demo.db"), lambda c: 4 if c == "admin" else None
        )
        self.c = self.app.test_client()
        self.c.set_cookie("session", "admin")

    def post(self, path, **data):
        return self.c.post(
            "/api/polaris/" + path,
            json=data,
            headers={"Origin": "https://ai.513sjbz.com", "X-Polaris-Admin": "1"},
        )

    def test_rights(self):
        self.assertEqual(self.c.post("/api/polaris/codes", json={}).status_code, 403)
        self.c.set_cookie("session", "guest")
        self.assertEqual(self.post("codes").status_code, 403)
        self.assertEqual(self.c.get("/api/polaris/overview").status_code, 403)

    def test_flow(self):
        code = self.post("codes").json["code"]
        pair = lambda: self.c.post(
            "/api/polaris-agent/pair", json={"code": code, "station": "cd89029e"}
        )
        token = pair().json["token"]
        self.assertEqual(pair().status_code, 403)
        sync = lambda t: self.c.post(
            "/api/polaris-agent/sync",
            headers={"Authorization": "Bearer " + t},
            json={
                "station": "cd89029e",
                "applied": 1,
                "version": "0.4.0",
                "local_pause": True,
                "desktop": "closed",
                "waiting": 1,
                "previews": 0,
                "error": "",
            },
        )
        self.assertEqual(sync("bad").status_code, 401)
        self.assertEqual(sync(token).json["revision"], 1)
        change = {"station": "cd89029e", "base_revision": 1, "minutes": 3, "paused": False}
        self.assertEqual(self.post("rules", **change).status_code, 200)
        self.assertEqual(self.post("rules", **change).status_code, 409)
        self.assertEqual(self.post("rules", **{**change, "minutes": 0}).status_code, 400)
        self.assertEqual(sync(token).json["minutes"], 3)
        ov = self.c.get("/api/polaris/overview")
        self.assertNotIn(token, ov.text)
        self.assertTrue(ov.json["devices"][0]["local_pause"])
        self.assertEqual(self.post("revoke", station="cd89029e").status_code, 200)
        self.assertEqual(sync(token).status_code, 401)


if __name__ == "__main__":
    unittest.main()
