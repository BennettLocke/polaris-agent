"""B live delivery receipts. Local observations do not prove remote delivery."""

import json
import sys
from datetime import datetime
from html import escape
from pathlib import Path

if __package__:
    from . import lab18
else:
    import lab18

OUT = Path(__file__).resolve().parents[2] / "local/diagnostics/v019"
HEADERS = (lab18.HEADERS[0], ("时间", "群名", "流程", "本机结果", "库存", "耗时", "备注"))
STATES = {
    "reserved": "已锁定",
    "submit": "提交中",
    "confirmed": "右侧已核对",
    "draft-stop": "草稿停发",
    "uncertain": "回执待核",
    "defer": "暂缓",
}


def call(op="status", *, full=True):
    return lab18.call(op, full=full, auto=True)


def summarize(events):
    receipts = {}
    for row in events:
        if row.get("g") not in (1, 2, 3, 4) or not row.get("id") or row.get("action") not in STATES:
            continue
        key = row["g"], row["id"]
        receipts[key] = row
    return sorted(receipts.values(), key=lambda x: x.get("at", ""), reverse=True)


def display(data):
    lines, rooms, _ = lab18.display(data)
    notices = data.get("notices")
    label = ("进货通知 · "+("值班时段内" if notices.get("duty") else "当前无值班回复" if "duty" in notices else "客户回复关闭")) if notices else "三个测试群 · 自动回复"
    lines[0] = lines[0].replace("只生成建议，不发送", label)
    last = summarize(data.get("delivery", []))
    if notices:
        last = [row for row in last if row.get("source") == 5 or row.get("source")==6 and "duty" in notices]
        lines[1] = lines[1].replace("本机自动回复已回读", "进货通知已回读")
        label = {"online":"在线","busy":"占用或间隔中","paused":"暂停","waiting":"等待执行"}.get(notices.get("state"), "待检查")
        lines[1] += "    队列快照 · " + label
    rows = []
    for e in last:
        rows.append(
            (
                lab18.clock(e),
                lab18.NAMES[e["g"]],
                (("值班提醒" if e["g"]==4 else "下班回复") if e.get("source")==6 else "内部通知" if e["g"]==4 else "进货通知") if notices else lab18.name(lab18.JUDGE, e.get("judge")),
                STATES[e["action"]],
                "—" if notices else lab18.name(lab18.STOCK, e.get("stock")),
                "—" if notices else str(e.get("latency", 0)) + " ms",
                e.get("cause", ""),
            )
        )
    counts = [sum(r["g"] == g and r["action"] == "confirmed" for r in last) for g in (1, 2, 3, 4)]
    lines[3] = (
        f"近期回读　 一群 {counts[0]} 条　 二群 {counts[1]} 条　 三群 {counts[2]} 条　 内部群 {counts[3]} 条　 其他状态 {len(rows) - sum(counts)} 条　　仅核对 B 本机气泡"
    )
    for i, row in enumerate(rooms):
        latest = next((r for r in reversed(data.get("reads", [])) if r.get("g") == i + 1), {})
        if latest.get("own"):
            rooms[i] = (*row[:8], "本机已发" if notices else "北极星已回", "已发", *row[10:])
    return lines, rooms, rows


def save(data):
    OUT.mkdir(parents=True, exist_ok=True)
    lines, rooms, rows = display(data)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>北极星 · 三群自动回复</title>
    <style>body{font:16px/1.65 Microsoft YaHei,sans-serif;max-width:1080px;margin:40px auto;padding:0 14px;color:#163948;background:#f5f8f9}
    table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:10px;border-bottom:1px solid #d6e4e5}th{background:#006e69;color:white}h1{font-size:25px}h2{font-size:19px;margin-top:22px}</style><h1>北极星 · 三群自动回复　0.19.0</h1>"""
    if data.get("notices"):
        html = html.replace("三群自动回复　0.19.0", "进货通知　" + escape(data["notices"].get("version",""))).replace("三群自动回复", "通知中心")
    html += f"<p>{datetime.now():%Y-%m-%d %H:%M:%S}　·　运行快照</p>" + "".join(
        "<p>" + escape(line) + "</p>" for line in lines
    )
    for heading, fields, table in zip(
        ("各群巡检", "近期通知与值班" if data.get("notices") else "近期自动回复"), HEADERS, (rooms, rows), strict=True
    ):
        html += (
            f"<h2>{heading}</h2><table><tr>"
            + "".join(f"<th>{item}</th>" for item in fields)
            + "</tr>"
        )
        for record in table:
            html += "<tr>" + "".join("<td>" + escape(str(x)) + "</td>" for x in record) + "</tr>"
        html += "</table>"
    html += "<p>最近 200 条发送日志按任务合并。提交中、结果待核或草稿停发均不计入成功，也不自动重发。接收端是否收到需由接收端核实。</p>"
    if not data.get("notices") and data.get("erp", {}).get("ok"):
        html += "<p>真实 ERP 与模型的独立模拟回放已完成，模拟结果不计入实发。</p>"
    (OUT / "report.html").write_text(html + "</html>", encoding="utf8")
    (OUT / "summary.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )


def window(root):
    return lab18.window(root, panel=sys.modules[__name__])


if __name__ == "__main__":
    snapshot = call(sys.argv[1] if len(sys.argv) > 1 else "status")
    save(snapshot)
    print(*display(snapshot)[0], sep="\n")
