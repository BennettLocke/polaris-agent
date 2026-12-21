import hashlib
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import console
import knowledge


class KnowledgeTest(unittest.TestCase):
    def setUp(self):
        f = tempfile.TemporaryDirectory()
        self.addCleanup(f.cleanup)
        path = os.path.join(f.name, "console.sqlite")
        self.c = console.create_app(path, lambda c: 9 if c == "admin" else None).test_client()
        self.c.set_cookie("session", "admin")
        self.url = "/api/polaris/knowledge"
        self.b = "/api/polaris-agent/knowledge"
        self.headers = {"X-Polaris-Admin": "1", "Origin": console.ORIGIN}
        self.station = "ec2b1005"
        self.secret = "T" * 48
        self.cred = {
            "digest": hashlib.sha256(self.secret.encode()).hexdigest(),
            "station": self.station,
        }
        with console.transaction(path) as q:
            q(
                "INSERT INTO polaris_device(station,digest,revision,applied,minutes,paused,seen,desktop) VALUES(?,?,1,1,5,0,?,'online')",
                self.station,
                "fake",
                int(time.time()),
            )
        self.path = path

    def get(self):
        return self.c.get(self.url).get_json()

    def post(self, op, **kwargs):
        v = kwargs.pop("base", self.get()["revision"])
        return self.c.post(self.url, json=dict(op=op, base=v, **kwargs), headers=self.headers)

    def pull(self, version="", events=None):
        with patch.object(knowledge.preview, "settings", return_value=self.cred):
            return self.c.post(
                self.b,
                json={
                    "station": self.station,
                    "worker": "0.21.1",
                    "version": version,
                    "events": events or [],
                },
                headers={"Authorization": "Bearer " + self.secret},
            )

    def test_auth(self):
        self.assertEqual(self.c.post(self.url, json={"op": "save"}).status_code, 403)
        self.assertEqual(
            self.c.post(
                self.url, json={}, headers=dict(self.headers, Origin="https://example.org")
            ).status_code,
            403,
        )
        self.assertEqual(self.c.post(self.b, json={"station": self.station}).status_code, 401)
        self.c.set_cookie("session", "guest")
        self.assertEqual(self.c.get(self.url).status_code, 403)
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET revoked=1")
        self.assertEqual(self.pull().status_code, 403)

    def test_cycle(self):
        d = self.get()
        self.assertEqual(len(d["documents"]), 7)
        card = dict(
            d["documents"][0]["live"],
            title="测试话术",
            source="内部来源不外发",
            aliases=["需要多大的泡袋"],
            groups=[2],
            expires="2099-12-31",
            starts="2023-01-01",
        )
        old = self.pull().json
        key = self.post("save", card=card).json["key"]
        self.assertEqual(self.post("save", base=1, card=card).status_code, 409)
        self.assertIsNone(self.pull(old["version"]).json["cards"])
        self.assertEqual(self.post("publish", id=key).status_code, 200)
        p = self.pull().json
        self.assertEqual(len(p["cards"]), 8)
        self.assertNotIn("内部来源", json.dumps(p, ensure_ascii=False))
        self.assertEqual(knowledge.digest(p["cards"]), p["version"])
        for g in (1, 2, 3):
            res = self.post("test", group=g, question=card["aliases"][0])
            self.assertEqual(res.json["route"], "faq" if g == 2 else "gap")
        self.assertEqual(self.post("withdraw", id=key).status_code, 200)
        self.assertEqual(self.pull().json["version"], old["version"])
        self.assertEqual(
            self.post("restore", id=key, event=self.get()["changes"][0]["event"]).status_code, 200
        )
        self.assertEqual(self.get()["changes"][0]["actor"], 9)
        self.assertIsNone(self.pull(old["version"]).json["cards"])

    def test_fail_closed(self):
        d = self.get()
        for changes in (
            {"audience": "internal"},
            {"answer": "目前有现货，请问需要多少？"},
            {"expires": "2001-01-01"},
            {},
        ):
            key = self.post("save", card=dict(d["documents"][0]["live"], **changes)).json["key"]
            self.assertEqual(self.post("publish", id=key).status_code, 400)
            self.assertEqual(d["digest"], self.get()["digest"])
        self.assertEqual(self.post("organize", question="发货日期？").status_code, 400)
        self.assertEqual(self.post("save", card={"title": []}).status_code, 400)

    def test_topics(self):
        e = {
            "g": 1,
            "id": "a" * 12,
            "case": "a" * 16,
            "variant": "b" * 16,
            "topics": ["box", "capacity"],
            "route": "faq",
            "sku": "",
            "topicId": "pilot-box",
            "version": "2",
        }
        for _ in range(2):
            self.assertEqual(self.pull(events=[e]).status_code, 200)
        self.assertEqual(len(self.get()["events"]), 1)
        self.assertEqual(self.pull(events=[dict(e, g=4)]).status_code, 400)
        self.assertEqual(self.pull(events=[dict(e, topics=["free text"])]).status_code, 400)
        self.assertEqual(self.pull(events=[dict(e, body="raw")]).status_code, 400)

    def test_private_model_request_and_fallback(self):
        with (
            patch.object(knowledge.preview, "settings", return_value={"mimo": "dummy"}),
            patch.object(knowledge.http.client, "HTTPSConnection") as https,
        ):
            conn = https.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = json.dumps(
                {
                    "stop_reason": "end_turn",
                    "content": [{"type": "text", "text": "请问您需要多大的泡袋呢？"}],
                }
            ).encode()
            res = self.post("organize", question="泡袋怎么选啊这是测试内容")
            self.assertEqual(res.json["provider"], "MiMo")
            sent = json.loads(conn.request.call_args.args[2])
            self.assertEqual(sent["messages"], [{"role": "user", "content": "泡袋规格"}])
            conn.getresponse.return_value.status = 503
            self.assertEqual(
                self.post("organize", question="泡袋怎么选").json["provider"], "参考话术"
            )
            self.assertEqual(self.get()["changes"], [])

    def test_draft_isolation_rejection_and_receipt(self):
        d = self.get()
        self.assertEqual(self.pull(d["digest"]).status_code, 200)
        self.assertEqual(self.get()["device"]["version"], d["digest"])
        card = dict(d["documents"][0]["live"], answer="这是非常重要的内部资料", audience="internal")
        key = self.post("save", card=card).json["key"]
        self.assertEqual(self.post("publish", id=key).status_code, 400)
        self.assertEqual(self.get()["revision"], d["revision"] + 1)
        self.assertIsNone(self.pull(d["digest"]).json["cards"])
        self.assertNotIn(card["answer"], json.dumps(self.pull().json, ensure_ascii=False))
        self.assertEqual(self.post("discard", id=key).status_code, 200)
        self.assertEqual(self.get()["digest"], d["digest"])

    def test_question_retention_and_deduplication_across_groups(self):
        e = {
            "g": 1,
            "id": "b" * 12,
            "case": "a" * 16,
            "variant": "c" * 16,
            "topics": ["bag"],
            "route": "gap",
            "sku": "",
            "topicId": "",
            "version": "0",
        }
        self.assertEqual(self.pull(events=[e, e, dict(e, g=3)]).status_code, 200)
        self.assertEqual(len(self.get()["events"]), 2)
        with patch.object(knowledge, "now", return_value=int(time.time()) + 31 * 86400):
            self.assertEqual(self.get()["events"], [])
        self.assertEqual(self.get()["events"], [])


if __name__ == "__main__":
    unittest.main()
