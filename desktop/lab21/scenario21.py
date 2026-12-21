"""B synthetic frames use the live knowledge worker, without any window handles."""

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
import scenario19 as old
from flow21 import KnowledgeRooms
from knowledge21 import decision, package, seeds


def run(root):
    slot = root / "slot"
    (slot / "control").mkdir(parents=True)
    (slot / "run").mkdir()
    path = slot / "control" / "knowledge21.json"
    cards = seeds()
    path.write_bytes(package(cards))

    def factory(*args):
        return KnowledgeRooms(*args, slot)

    old.ReplyRooms = factory
    result = old.run(root / "stock")
    ocr = old.w.LocalTextRecognizer()
    link = old.scenario18.link if old.scenario18.real else old.Stock()
    app = factory(ocr, root / "knowledge", link)

    def sample(frame, g):
        for _ in range(4):
            gate, out = app.sample(frame, g)
            assert gate["state"] == "pending", gate
            v = app.commit(out)
            if v["readState"] != "checking":
                return v
        raise AssertionError("transition")

    for g in range(1, 4):
        assert not sample(old.frame(g), g).get("ticket")
    count = 0
    for g, query in enumerate(("半斤能装下吗？", "泡袋怎么选？", "礼盒怎么选？"), 1):
        q = old.frame(g, query)
        assert sample(q, g)["fresh"] == 1
        for _ in range(16):
            time.sleep(0.15)
            v = sample(q, g)
            if v["preview"] != 1:
                break
        assert v.get("ticket") and v["source"] == 4, (
            g,
            v["judge"],
            v["preview"],
            v.get("source"),
            app.readers[g].items[-1].message.text,
            app.readers[g].items[-1].message.method,
        )
        card = decision(query, cards, g)[1]
        assert v["reply"] == card["answer"] and card["id"] == v["kbId"]
        assert app.action(q, g, "E")["state"] == "blank"
        draft = old.painted(q, v["reply"])
        if g == 3:
            path.write_bytes(package([]))
            assert app.action(draft, g, "D")["state"] == "revoked"
            assert not sample(q, g).get("ticket")
            path.write_bytes(package(cards))
            assert not sample(q, g).get("ticket")
        else:
            assert app.action(draft, g, "D")["state"] == "ready"
            assert app.action(old.painted(q, v["reply"], True), g, "V")["state"] == "received"
        count += 1
    log = [json.loads(x) for x in (slot / "run/knowledge21.jsonl").read_text("utf8").splitlines()]
    assert len([e for e in log if e["route"] == "faq"]) == 3
    assert all("text" not in e and "name" not in e for e in log)
    return dict(result, knowledge=count, revoked=True, echoCount=2)


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--erp"]):
        raise RuntimeError("mode")
    with tempfile.TemporaryDirectory() as base:
        print(json.dumps(run(Path(base))))
