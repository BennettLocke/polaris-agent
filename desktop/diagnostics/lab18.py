"""Office A status and fixed supervisor operations. No content or address commands."""

import json
import os
import queue
import subprocess
import sys
import threading
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local/diagnostics/v018"
OPS = ("status", "hold", "resume", "stop", "reload", "rollback")
NAMES = ("", "北极星测试群", "北极星测试群2", "北极星测试群3", "北极星通知中心")
REMOTE = r"""
from pathlib import Path
import os,time,json,uuid
root=Path(os.environ['PROGRAMDATA'])/'Polaris-B'/slot
def read(name):
    try:return json.loads((root/name).read_text("utf-8-sig"))
    except (ValueError,OSError):return {}
def tail(name,n):
    p=root/'run'/(name+'.jsonl')
    items=[]
    if p.is_file():
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-56000))
            for line in f.read().splitlines()[-n:]:
                try:items.append(json.loads(line))
                except ValueError:pass
    return items
h=read('run/health.json')
p=read('run/progress.json')
p.pop('preview',None)
age=round(time.time()-(root/'run/health.json').stat().st_mtime,2) if h else -1
if op!='status':
    if not h.get('armed') or not 0<=age<=12 or op not in ('hold','resume','stop','reload','rollback'):
        raise ValueError('session')
    req=read('control/request.json')
    if op!='stop' and (h.get('requested') or (req.get('session')==h['session'] and req.get('id')!=h['seen'])):
        raise ValueError('pending')
    k=uuid.uuid4().hex
    q=root/'control'/(k+'.tmp')
    q.write_text(json.dumps(dict(op=op,session=h['session'],id=k)),'utf8')
    q.replace(root/'control/request.json')
for key in ('session','seen'):h.pop(key,None)
man=tail('manager',18)
for item in man:item.pop('session',None)
metrics=measure(root/'run') if full else {}
print(json.dumps(dict(health=h,progress=p,age=age,groups=read('run/counters.json'),steps=tail('trace',120),
    reads=tail('reads',50),manager=man,metrics=metrics,errors=tail('diagnostics',12),
    notices=read('run/purchase22.json') if slot=='Lab19' and ((h.get('v') or '').startswith('0.29.') or len(h.get('version') or '')==64 and all(c in '0123456789abcdef' for c in h['version']) and (root/'versions'/h['version']/'flow22.py').is_file()) else {},
    delivery=tail('delivery',200),inputs=tail('input',12),scenarios=read('results/regress.json'),erp=read('results/erp.json')),ensure_ascii=True))
"""


def replay():
    """Run only the fixed after-OCR replay in a separate process under the maintenance user."""
    sys.path.insert(0, str(ROOT / "local/deployment"))
    import station_a

    script = (ROOT / "desktop/lab18/stream18.py").read_bytes()
    cmd = (
        r'cd /d "%ProgramData%\Polaris-B\AutoIM\Reader15" && ..\runtime\python.exe -I -B -X utf8 -'
    )
    result = json.loads(station_a.ssh(cmd, script, timeout=180))
    snapshot = call()
    if not stream_matches(result, snapshot):
        raise ValueError("replay incomplete or version changed")
    result["finished"] = datetime.now().isoformat(timespec="seconds")
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "stream.json.tmp"
    tmp.write_text(json.dumps(result), encoding="utf8")
    tmp.replace(OUT / "stream.json")
    save(snapshot)
    return snapshot


def stream_matches(result, snapshot):
    return (
        isinstance(result, dict)
        and result.get("ok") is True
        and bool(result.get("revision"))
        and result["revision"] == snapshot["health"].get("version")
        and result.get("groups") == [180] * 3
        and result.get("restoredBatches") == 18
        and result.get("cleanRereads") == 180
        and result.get("duplicatePairs") == 144
    )


def call(op="status", *, full=True, auto=False):
    if op not in OPS:
        raise ValueError("unknown control")
    sys.path.insert(0, str(ROOT / "local/deployment"))
    import station_a

    module = Path(__file__).with_name("metrics18.py").read_text("utf8") if full else ""
    slot = "Lab19" if auto else "Lab18"
    command = f"{module}\nslot={slot!r}\nop={op!r}\nfull={full is True!r}\n" + REMOTE
    return json.loads(station_a.ssh("python -B -", command.encode(), timeout=15))


HEADERS = (
    (
        "群名",
        "已读次数",
        "新增",
        "提及",
        "超时",
        "员工",
        "本机",
        "未衔接",
        "最近判断",
        "建议",
        "库存",
        "最近读取",
    ),
    ("时间", "群名", "新增", "判断", "建议", "款号", "库存", "来源", "生成耗时"),
)
JUDGE = ("静默", "等人工", "提及", "到时", "已接手", "待核对", "待回访", "转人工")
STOCK = (
    "—",
    "有货",
    "无货",
    "未知",
    "缺款号",
    "不唯一",
    "商品资料",
    "免查",
    "足够",
    "不足",
    "单位不符",
)
SOURCE = ("—", "MiMo", "备用话术", "服务降级", "标准话术")
STAGE = ("—", "在生成", "已生成", "服务异常", "待核对", "过期")


def name(seq, value):
    return seq[value] if type(value) is int and 0 <= value < len(seq) else "—"


def clock(row):
    return (row.get("at") or "")[11:19] or "—"


def stage(row):
    if row.get("badgeCheck") == 3:
        return "未读待核"
    return "已撤销" if row.get("withdrawn") else name(STAGE, row.get("preview"))


def display(data):
    h, p, stats = data["health"], data["progress"], data["groups"]
    live = (
        h.get("armed")
        and 0 <= data["age"] < 12
        and p.get("pid") == h.get("worker")
        and h.get("worker")
    )
    state = "未启动"
    if h:
        state = (
            "心跳过期"
            if not 0 <= data["age"] < 12
            else {
                "idle": "等待启动",
                "running": "运行中",
                "blocked": "已暂停",
                "stopped": "已停止",
            }.get(h.get("phase"), h.get("phase"))
        )
    count = stats.get("reads", 0)
    lines = [
        f"B　{state}    ·    {clock(h)}    ·    巡检 {count} 次    ·    只生成建议，不发送",
        (p.get("hint", "") or "").replace("\r\n", "    ")
        if live
        else h.get("reason") or "等待桌面读取器，表中保留上次记录。",
        f"保护触发 {stats.get('holds', 0)} 次    轻微移动 {stats.get('smallMoves', 0)} 次    重取画面 {stats.get('discards', 0)} 次    补读 {stats.get('backfill', 0)} 条    重启 {h.get('restarts', 0)} 次    读取重试 {stats.get('retries', 0)} 次",
        f"切群 {stats.get('switches', 0)} 次    未读优先 {stats.get('priority', 0)} 次    暂缓定位 {stats.get('defers', 0)} 次    超过 55 秒后复查 {stats.get('rescanned', 0)} 次    模块 {(h.get('version') or '—')[:12]}",
    ]
    groups = []
    rooms = stats.get("rooms") or []
    for g in range(1, 4):
        q = rooms[g] if g < len(rooms) else {}
        groups.append(
            (
                NAMES[g],
                *(
                    q.get(k, 0)
                    for k in ("visits", "fresh", "mention", "due", "staff", "right", "openGaps")
                ),
                name(JUDGE, q.get("judge")),
                stage(q),
                name(STOCK, q.get("stock")),
                clock(q),
            )
        )
    events = data.get("metrics", {}).get("events")
    if events is None:
        events = []
        previous = {}
        for r in data.get("reads", []):
            g = r["g"]
            key = (r.get("judge"), r.get("preview"), r.get("withdrawn"))
            if previous.get(g) != key or r.get("fresh"):
                events.append(r)
            previous[g] = key
    rows = [
        (
            clock(e),
            name(NAMES, e.get("g")),
            e.get("fresh", 0),
            name(JUDGE, e.get("judge")),
            stage(e),
            e.get("sku") or "—",
            name(STOCK, e.get("stock")),
            name(SOURCE, e.get("source")),
            str(e["latency"]) + " ms" if e.get("latency") else "—",
        )
        for e in reversed(events)
    ]
    return lines, groups, rows


def save(data):
    lines, groups, rows = display(data)
    OUT.mkdir(parents=True, exist_ok=True)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>北极星 · 客服流程预演</title>
<style>body{font:16px/1.6 Microsoft YaHei,sans-serif;max-width:1100px;margin:38px auto;color:#15374c;background:#f3f7fa}
table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:10px;border-bottom:1px solid #dae5e7}
th{background:#00716e;color:white}h1{font-size:25px}h2{font-size:19px}p{margin:8px 0}</style><h1>北极星 · 客服流程预演　0.18.0</h1>"""
    html += f"<p>快照生成于 {datetime.now():%Y-%m-%d %H:%M:%S}。巡检统计从此版本首次启动累计。</p>"
    html += "".join("<p>" + escape(line) + "</p>" for line in lines)
    m = data.get("metrics")
    if m:
        html += f"""<h2>企业微信现场</h2><p>读取记录跨度 {m["seconds"]} 秒，覆盖三群 {m["rounds"]} 轮。
        已建议 {m["generated"]} 次，看到人工发言并撤销 {m["withdrawn"]} 次，其中五分钟内由建议到接手 {m["completed"]} 次。</p>
        <p>分群最长回访间隔依次为 {"、".join(map(str, m["gaps"]))} 秒，包含人工操作与重载。超过 55 秒共 {m["slow"]} 次，日志异常 {m["invalid"]} 条。</p>"""
    for title, cols, table in zip(
        ("分群记录", "最近状态变化"), HEADERS, (groups, rows), strict=True
    ):
        html += (
            f"<h2>{title}</h2><table><tr>"
            + "".join("<th>" + escape(k) + "</th>" for k in cols)
            + "</tr>"
        )
        for r in table:
            html += "<tr>" + "".join("<td>" + escape(str(cell)) + "</td>" for cell in r) + "</tr>"
        html += "</table>"
    reasons = {
        "foreground": "前台变化",
        "activity": "输入活动（旧版未细分）",
        "button": "按键或按钮按住",
        "small-move": "微小移动",
        "pointer": "鼠标移动",
        "input-tick": "输入时间变化",
        "older-tick": "输入时间回退",
    }
    if data.get("inputs"):
        html += "<h2>最近的操作保护</h2><p>保护期间暂停切群，画面可核实时继续读取。不记录键入内容。启动时尚未识别群的记录单列。</p>"
        html += "<table><tr><th>时间</th><th>当前群</th><th>动作</th><th>原因</th></tr>"
        for item in reversed(data["inputs"]):
            title = name(NAMES, item.get("active")) or "尚未定位"
            action = "暂缓切群" if item["action"] == "hold" else "允许切群"
            reason = reasons.get(item.get("reason"), "暂未分类")
            html += f"<tr><td>{escape(clock(item))}</td><td>{title}</td><td>{action}</td><td>{reason}</td></tr>"
        html += "</table>"
    html += "<h2>模拟回放</h2><p>模拟气泡独立于企微现场。巡检次数不能换算为消息识别率。</p>"
    for k, desc in (("erp", "真实 ERP 查询"), ("scenarios", "离线模拟库存")):
        t = data.get(k, {})
        if t.get("ok"):
            when = datetime.fromtimestamp(t["at"]).strftime("%m-%d %H:%M:%S")
            source = name(SOURCE, t["source"]) if k == "erp" else "模拟回复"
            stock = {
                "short": "可用量不足",
                "available": "有可用库存",
                "enough": "可用量足够",
                "unit": "单位不符",
                "zero": "无库存",
            }.get(t["stock"], "待核对")
            html += f"<p>{when}　{desc}　{escape(t['sku'])}　{stock}　{source}　{t['latencyMs']} ms　模块 {escape(t['revision'][:12])}</p>"
    try:
        stream = json.loads((OUT / "stream.json").read_text("utf8"))
    except (ValueError, OSError):
        stream = {}
    if stream_matches(stream, data):
        at = escape(str(stream.get("finished", "")).replace("T", " "))
        html += f"<p>{at}　识别后的消息连续性回放通过。三个群各计 180 条，含 144 对相邻同文。重载后核对 18 批，180 次重复读取均无新增。此项不测图片识别。</p>"
    (OUT / "report.html").write_text(html + "</html>", encoding="utf8")
    (OUT / "summary.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )


def window(root, *, panel=None):
    if panel is None:
        panel = sys.modules[__name__]
    automatic = panel is not sys.modules[__name__]
    import tkinter as tk
    from tkinter import ttk

    top = tk.Toplevel(root)
    top.title(
        "北极星   /   B 三群任务与回执"
        if automatic
        else "北极星   /   客服流程预演    v0.18.0"
    )
    top.geometry("1040x690")
    top.configure(bg="#eff5f6")
    labels = []
    for i in range(4):
        label = tk.Label(
            top,
            anchor="w",
            padx=18,
            pady=8,
            bg="#163847" if i == 0 else "#eff5f6",
            fg="white" if i == 0 else "#17485b",
            font=("Microsoft YaHei UI", 14 if i == 0 else 10),
        )
        label.pack(fill="x")
        labels.append(label)
    bar = tk.Frame(top, bg="#eff5f6")
    bar.pack(fill="x", padx=16, pady=8)
    msg = tk.StringVar(value="读取 B 状态中")
    tk.Label(top, textvariable=msg, anchor="w", fg="#865510", bg="#eff5f6", padx=18).pack(fill="x")
    tables = []
    for row, cols in enumerate(panel.HEADERS):
        table = ttk.Treeview(top, columns=cols, show="headings", height=3 if not row else 9)
        for j, col in enumerate(cols):
            table.heading(col, text=col)
            table.column(
                col, width=136 if j == 0 and not row else 71 if not row else 113, anchor="center"
            )
        table.pack(fill="both", expand=True, padx=16, pady=8)
        tables.append(table)
    q = queue.Queue()
    pending = set()

    def submit(key):
        if key in pending:
            return
        pending.add(key)
        if key == "stream":
            msg.set("正在独立回放 540 条模拟记录，不操作企微。")

        def work():
            try:
                if key == "stream":
                    q.put((key, replay(), None))
                    return
                q.put(
                    (
                        key,
                        panel.call("status" if key == "report" else key, full=key == "report"),
                        None,
                    )
                )
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
                q.put((key, None, type(e).__name__))

        threading.Thread(target=work, daemon=True).start()

    def receive():
        while not q.empty():
            key, d, err = q.get()
            pending.discard(key)
            if err:
                msg.set("连接或操作失败，请核对 B 心跳及授权。" + err)
                labels[0].configure(text="连接异常，以下为上次快照")
                continue
            try:
                lines, groups, rows = panel.display(d)
                if automatic:
                    top.title("北极星   /   " + ( "通知中心 " + d["notices"].get("version","") if d.get("notices") else "B 三群任务与回执"))
                if key in ("report", "stream"):
                    panel.save(d)
                    os.startfile(panel.OUT / "report.html")
                    msg.set("已生成本次巡检报告。")
                    continue
                for lb, text in zip(labels, lines, strict=True):
                    lb.configure(text=text)
                for table, items in zip(tables, (groups, rows), strict=True):
                    table.delete(*table.get_children())
                    for item in items:
                        table.insert("", "end", values=item)
                if "stream" in pending:
                    continue
                msg.set(
                    (
                        "关闭本窗口不会停止 B，停止请点「停止全部」。"
                        if automatic
                        else "只生成建议。关闭本窗口不影响 B 的巡检。"
                    )
                    if key == "status"
                    else "已提交 " + key + "，请核实运行状态。"
                )
            except (OSError, IndexError, KeyError, ValueError, TypeError):
                msg.set("数据暂不完整，等待下次刷新。")
        top.after(400, receive)

    def refresh():
        submit("status")
        top.after(5000, refresh)

    if automatic:
        import webbrowser
        if __package__:
            from . import resume22
        else:
            import resume22
        tk.Button(bar, text="核验 B 版本", bg="#145878", fg="white", relief="flat",
                  font=("Microsoft YaHei UI", 10), padx=10, pady=4,
                  command=lambda: resume22.start(top)).pack(side="right",padx=4)

        tk.Button(
            bar, text="网站通知中心", bg="#145878", fg="white", relief="flat",
            padx=12, pady=4,
            command=lambda: webbrowser.open("https://ai.513sjbz.com/admin/polaris#purchase", new=2),
        ).pack(side="right", padx=4)

    for text, key in [
        ("暂停", "hold"),
        ("继续", "resume"),
        ("空闲更新", "reload"),
        ("回退", "rollback"),
        ("回放 540 条", "stream"),
        ("报告", "report"),
        ("停止全部", "stop"),
    ]:
        if automatic and key == "stream":
            continue
        tk.Button(
            bar,
            text=text,
            bg="#a63232" if key == "stop" else "#006e69",
            fg="white",
            relief="flat",
            font=("Microsoft YaHei UI", 10),
            padx=14,
            pady=4,
            command=lambda k=key: submit(k),
        ).pack(side="left", padx=4)
    refresh()
    receive()
    return top


if __name__ == "__main__":
    data = (
        replay()
        if sys.argv[1:] == ["stream"]
        else call(sys.argv[1] if len(sys.argv) > 1 else "status")
    )
    save(data)
    for line in display(data)[0]:
        print(line)
    print(OUT / "report.html")
