import shutil
from pathlib import Path

import pytest
import yaml

from polaris.engine import Polaris
from polaris.fixtures import question
from polaris.tools import ROOT, load_skills


def test_changed_schedule_never_stops_scheduler(tmp_path):
    engine = Polaris(tmp_path)
    engine.enable("stock_warning", True)
    engine.daily("2026-12-18", "17:30")
    engine.approve(engine.state()["tasks"][0]["id"])
    engine.configure_digest("18:20", "MANAGEMENT")
    assert "跳过" in engine.daily("2026-12-18", "18:20")
    engine.daily("2026-12-19", "18:20")
    assert len(engine.state()["tasks"]) == 2


def test_unbound_factory_cannot_receive_owner_replies(tmp_path):
    engine = Polaris(tmp_path)
    engine.bind("B", None)
    engine.dispatch("customer.message", "a", question("在吗", "owner", True, room="G-B"))
    assert not engine.state()["tasks"]


def test_unbind_after_owner_reply(tmp_path):
    engine = Polaris(tmp_path)
    engine.dispatch("customer.message", "a", question("在吗", "owner", True, room="G-B"))
    task = engine.state()["tasks"][0]
    engine.bind("B", None)
    engine.bind("B", "G-B")
    with pytest.raises(ValueError):
        engine.approve(task["id"])


@pytest.mark.parametrize(
    "updates", [{"mode": "live"}, {"tools": ["send"]}, {"handler": "shell"}, {"framework": "0.2"}]
)
def test_skill_refuses_unsafe_definitions(tmp_path, updates):
    folder = Path("skills") / "purchase_notify"
    shutil.copytree(ROOT / folder, tmp_path / folder)
    manifest = tmp_path / folder / "manifest.yaml"
    info = yaml.safe_load(manifest.read_text("utf-8"))
    manifest.write_text(yaml.safe_dump({**info, **updates}), "utf-8")
    with pytest.raises(ValueError):
        load_skills(tmp_path / "skills")
