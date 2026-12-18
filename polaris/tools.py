from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from .fixtures import ORDER

ROOT = Path(__file__).resolve().parent.parent
HANDLERS = {
    "purchase": ("purchase.required", set()),
    "reply": ("customer.message", {"inventory"}),
    "timeout": ("timer.expired", set()),
    "digest": ("schedule.daily", {"shortages"}),
}


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    title: str
    description: str
    version: str
    framework: Literal["0.1"]
    mode: Literal["simulation"]
    event: str
    handler: str
    tools: tuple[str, ...]
    enabled: bool


def load_skills(directory=ROOT / "skills"):
    skills = {}
    for path in sorted(directory.glob("*/manifest.yaml")):
        item = Skill.model_validate(yaml.safe_load(path.read_text("utf-8")))
        if (
            item.id != path.parent.name
            or item.id in skills
            or not path.with_name("SKILL.md").is_file()
        ):
            raise ValueError("技能目录或说明不完整")
        if item.handler not in HANDLERS or HANDLERS[item.handler] != (item.event, set(item.tools)):
            raise ValueError("未经允许的事件或工具")
        skills[item.id] = item
    return skills


@dataclass(frozen=True)
class Lookup:
    status: str
    message: str


class SimulationTools:
    """Only typed read operations can be requested by skills. No live adapter."""

    def __init__(self):
        self.skills = load_skills()

    def call(self, skill, name, *args):
        if skill not in self.skills or name not in self.skills[skill].tools:
            raise PermissionError("未授权的工具")
        return {"inventory": self.inventory, "shortages": self.shortages}[name](*args)

    def inventory(self, sku):
        return {
            "BX01": Lookup("available", "山水红盒有现货，请告诉我需要的数量，我再帮您核对。"),
            "TN00": Lookup("empty", "这款目前没有现货。"),
            "OFFLINE": Lookup("timeout", "库存查询超时"),
        }.get(sku, Lookup("unknown", "未找到商品"))

    def shortages(self):
        return [
            f"{r['item']} 缺 {r['ordered'] - r['available']} {r['unit']}"
            for r in ORDER["lines"]
            if r["ordered"] > r["available"]
        ]

    def knowledge(self, query):
        return Lookup("disabled", "知识库尚未启用")
