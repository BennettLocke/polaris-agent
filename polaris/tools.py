from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict

from .fixtures import ORDER

ROOT = Path(__file__).resolve().parent.parent
HANDLERS = {
    "notice": ("sales.created", set()),
    "purchase": ("purchase.required", set()),
    "reply": ("customer.message", {"inventory"}),
    "timeout": ("timer.expired", set()),
    "digest": ("schedule.daily", {"shortages"}),
}


class Notice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    target: Literal["INTERNAL", "MANAGEMENT"]
    template: str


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
    notice: Notice | None = None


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
        if item.handler == "notice":
            config = Notice.model_validate(
                yaml.safe_load(path.with_name("config.yaml").read_text("utf-8"))
            )
            rest = config.template.replace("{order_id}", "")
            if len(config.template) > 180 or "{" in rest or "}" in rest or rest == config.template:
                raise ValueError("模板仅允许插入模拟单号")
            item = item.model_copy(update={"notice": config})
        skills[item.id] = item
    return skills


@dataclass(frozen=True)
class Lookup:
    status: str
    message: str


class InventoryReader(Protocol):
    def inventory(self, sku: str) -> Lookup: ...


class SimulationTools:
    """Only typed read operations can be requested by skills. No live adapter."""

    def __init__(self, local=None, inventory_provider: InventoryReader | None = None):
        self.inventory_provider = inventory_provider
        self.skills = load_skills()
        if local:
            for key, item in load_skills(local).items():
                if item.handler != "notice" or key in self.skills or item.enabled:
                    raise ValueError("本地技能只支持新建默认关闭的内部提醒")
                self.skills[key] = item

    def call(self, skill, name, *args):
        if skill not in self.skills or name not in self.skills[skill].tools:
            raise PermissionError("未授权的工具")
        return {"inventory": self.inventory, "shortages": self.shortages}[name](*args)

    def inventory(self, sku):
        if self.inventory_provider is not None:
            return self.inventory_provider.inventory(sku)
        return {
            "BX01": Lookup("available", "山水红盒有现货，请告诉我需要的数量，我再帮您核对。"),
            "TN00": Lookup("empty", "这款目前没有现货。"),
            "PRIVATE": Lookup("denied", "无查询权限"),
            "OFFLINE": Lookup("timeout", "库存查询超时"),
        }.get(sku, Lookup("unknown", "未找到商品"))

    def shortages(self):
        return [
            f"{r['item']} 缺 {r['ordered'] - r['available']} {r['unit']}"
            for r in ORDER["lines"]
            if r["ordered"] > r["available"]
        ]

    def knowledge(self, query, audience=None, today=None):
        if audience is None:
            return Lookup("disabled", "知识库尚未启用")
        records = {
            "包装说明": ("external", "山水红盒每件 40 套。"),
            "仓库流程": ("internal", "先核对模拟采购单，再确认收货。"),
        }
        if query not in records:
            return Lookup("unknown", "没有已审核条目")
        scope, answer = records[query]
        if (
            audience not in {"internal", "external"}
            or scope == "internal"
            and audience != "internal"
        ):
            return Lookup("denied", "无权查看")
        if (today or date.today()) > date(2030, 12, 31):
            return Lookup("expired", "条目已过期")
        return Lookup("available", answer)
