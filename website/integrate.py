"""Only run against a private copy of the current admin tree."""

import shutil
from pathlib import Path

root = Path(__file__).resolve().parent
src = root / "stage/admin/src"
p = src / "App.tsx"
s = p.read_text(encoding="utf8")


def sub(a, b):
    global s
    assert s.count(a) == 1, a
    s = s.replace(a, b)


if "import { PolarisPage }" in s:
    if "managePolaris" not in s or "<PolarisPage" not in s:
        raise RuntimeError("Check the existing admin route and role guard before updating it.")
else:
    sub("  BarChart3,", "  MonitorCog,\n  BarChart3,")
    sub(
        "import { SettingsPage }",
        'import { PolarisPage } from "./PolarisPage";\nimport { SettingsPage }',
    )
    sub('| "suppliers" | "settings";', '| "suppliers" | "polaris" | "settings";')
    sub(
        '  { key: "settings",',
        '  { key: "polaris", label: "桌面智能体", icon: MonitorCog },\n  { key: "settings",',
    )
    sub('["settings"].includes(item.key)', '["settings","polaris"].includes(item.key)')
    sub(
        '  settings: { title: "设置",',
        '  polaris: { title: "桌面智能体", desc: "站点状态与客服规则", status: "模拟演练" },\n  settings: { title: "设置",',
    )
    sub(
        "  const allowedNavGroups =",
        '  const managePolaris = user.is_admin === 1 || user.role === "admin";\n  const allowedNavGroups =',
    )
    sub(
        'group.items.filter((item) => (item.key !== "settings"',
        'group.items.filter((item) => (item.key !== "polaris" || managePolaris)\n        && (item.key !== "settings"',
    )
    sub(
        'if ((route === "settings" && !hasPermission',
        'if ((route === "polaris" && !managePolaris) ||\n        (route === "settings" && !hasPermission',
    )
    sub(
        '      {route === "dashboard" ? (',
        '      {route === "polaris" && managePolaris ? (\n        <PolarisPage />\n      ) : route === "dashboard" ? (',
    )
    p.write_text(s, encoding="utf8")
for name in (
    "PolarisPage.tsx",
    "polaris.css",
    "KnowledgePage.tsx",
    "knowledge.css",
    "PurchasePage.tsx",
    "PurchaseParallel.tsx",
    "purchase.css",
):
    shutil.copyfile(root / name, src / name)
