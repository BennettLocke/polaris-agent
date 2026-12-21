"""Cloud knowledge launcher and relay contract. No SSH connection or live writes."""

import hashlib

import pytest

from desktop.lab21 import library as lib


def test_local_versions(tmp_path):
    cards = lib.seeds()
    key = cards[0]["id"]
    for v in (1, 2):
        cards[0]["revision"] = v
        lib.store("version-" + hashlib.sha256(lib.package(cards)).hexdigest(), cards, tmp_path)
    lib.store("version-invalid", cards, tmp_path)
    assert [c["revision"] for c in lib.history(key, tmp_path)] == [2, 1]


def test_knowledge_window(monkeypatch):
    from desktop.lab21 import center

    launched = []
    monkeypatch.setattr(
        center.webbrowser, "open", lambda url, new: launched.append((url, new)) or True
    )
    center.open_center()
    assert launched == [("https://ai.513sjbz.com/admin/polaris#knowledge", 2)]
    assert not hasattr(lib, "remote")


def test_sync_digest_and_anonymous_fields():
    from desktop.lab21.cloud21 import check, summary

    cards = lib.seeds()
    raw = lib.package(cards)
    digest = hashlib.sha256(raw).hexdigest()
    assert check({"cards": cards, "version": digest}, "") == raw
    assert check({"cards": None, "version": digest}, digest) is None
    with pytest.raises(ValueError):
        check({"cards": None, "version": digest}, "")
    with pytest.raises(ValueError):
        check({"cards": [], "version": digest}, digest)
    event = {
        "g": 1,
        "id": "a" * 12,
        "case": "b" * 16,
        "variant": "c" * 16,
        "topics": ["bag"],
        "route": "faq",
        "sku": "",
        "topicId": "pilot-bag",
        "revision": 2,
        "sender": "private sender",
        "text": "private message",
    }
    assert set(summary(event)) == {
        "g",
        "id",
        "case",
        "variant",
        "topics",
        "route",
        "sku",
        "topicId",
        "version",
    }
