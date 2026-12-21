"""Offline fixtures and local diagnostic history, never part of publication."""

import hashlib
import json
import uuid
from datetime import date
from pathlib import Path

from .knowledge21 import TOPICS, decision, package, seeds

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "local" / "knowledge21"


def proposal(cards, form, withdraw=False):
    prior = next((x for x in cards if x["id"] == form["id"]), None)
    if withdraw and not prior:
        raise ValueError("当前没有已发布版本")
    rest = [c for c in cards if c != prior]
    if not withdraw:
        if not form["reviewer"].strip() or form["reviewer"].startswith("测试样例"):
            raise ValueError("审核通过后请填写审核人")
        if form["expires"] < date.today().isoformat():
            raise ValueError("复核日期已过")
        item = dict(
            form, revision=(prior["revision"] + 1 if prior else form["revision"]), state="published"
        )
        rest.append(item)
    package(rest)
    return rest


def store(name, data, home=HOME):
    home.mkdir(parents=True, exist_ok=True)
    path = home / (name + ".json")
    temp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    temp.replace(path)


def read(name, default, home=HOME):
    path = home / (name + ".json")
    return json.loads(path.read_text("utf8")) if path.exists() else default


def history(key, home=HOME):
    versions = {}
    for path in home.glob("version-*.json"):
        cards = json.loads(path.read_text("utf8"))
        if "version-" + hashlib.sha256(package(cards)).hexdigest() != path.stem:
            continue
        for card in cards:
            if card["id"] == key:
                versions[card["revision"]] = card
    return [versions[v] for v in sorted(versions, reverse=True)]


def aggregate(events):
    counts = {}
    clean = set()
    for event in events:
        case = event["g"], event["case"]
        clean.add(case)
        for topic in set(event["topics"]):
            if topic not in TOPICS:
                continue
            stats = counts.setdefault(
                topic,
                {"cases": set(), "rooms": set(), "miss": set(), "variants": set(), "last": ""},
            )
            stats["cases"].add(case)
            stats["rooms"].add(event["g"])
            stats["variants"].add(event["variant"])
            stats["last"] = max(stats["last"], event["at"])
            if (
                event["route"] in ("gap", "expired", "conflict", "excluded")
                or topic == "other"
                and event["route"] == "model"
            ):
                stats["miss"].add(case)
    ranks = [
        (k, len(x["cases"]), len(x["rooms"]), len(x["miss"]), len(x["variants"]), x["last"])
        for k, x in counts.items()
    ]
    return len(clean), sorted(ranks, key=lambda r: (-r[3], -r[1], r[0]))


def replay(cards):
    examples = [(q, c["id"]) for c in seeds() for q in c["aliases"]]
    return [
        (q, expected, (decision(q, cards, 1)[1] or {}).get("id", "")) for q, expected in examples
    ]
