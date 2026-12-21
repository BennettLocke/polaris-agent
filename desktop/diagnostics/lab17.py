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
OUT = ROOT / "local/diagnostics/v0171"
OPS = ("status", "hold", "resume", "stop", "reload", "rollback")
NAMES = ("", "北极星测试群", "北极星测试群2", "北极星测试群3")
REMOTE = r"""
from pathlib import Path
import os,time,json,uuid
root=Path(os.environ['PROGRAMDATA'])/'Polaris-B/Lab17'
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
    scenarios=read('results/scenarios.json'),old=read('../Lab16/results/stage-0.json').get('state','')),ensure_ascii=True))
"""


def call(op="status", *, full=True):
    if op not in OPS:
        raise ValueError("unknown control")
    sys.path.insert(0, str(ROOT / "local/deployment"))
    import station_a

    module = Path(__file__).with_name("metrics17.py").read_text("utf8") if full else ""
    command = f"{module}\nop={op!r}\nfull={full is True!r}\n" + REMOTE
    return json.loads(station_a.ssh("python -B -", command.encode(), timeout=15))


def audit(p):
    events = p.get("events", [])
    if (
        not isinstance(events, list)
        or len(events) > 18
        or type(p.get("verified", 0)) is not int
        or type(p.get("pending", False)) is not bool
        or any(not isinstance(e, str) or e.count(" ") != 1 for e in events)
    ):
        raise ValueError("budget")
    try:
        stamped = [(datetime.fromisoformat(s), key, s) for key, s in (e.split(" ") for e in events)]
        if any(d.tzinfo is None for d, _, _ in stamped):
            raise ValueError("timestamp")
    except (TypeError, ValueError) as exc:
        raise ValueError("timestamp") from exc
    attempts = {}
    locked = None
    last = None
    for stamp, key, ts in sorted(stamped):
        number = int(key[:2])
        if stamp.tzinfo is None or not 38 <= number <= 46:
            raise ValueError("number")
        dt = (stamp - last).total_seconds() if last else None
        if key == f"{number}-a-attempt":
            if (
                locked is not None
                or number in attempts
                or (dt is not None and dt < 30)
                or (number >= 41 and number - 3 not in attempts)
            ):
                raise ValueError("reservation")
            locked = number
            attempts[number] = {
                "number": number,
                "group": 1 + (number - 36) % 3,
                "at": ts,
                "wait": dt,
            }
        elif locked == number and key == f"{number}-b-verified":
            attempts[number]["ok"] = ts
            locked = None
            last = stamp
        else:
            raise ValueError("order")
    if len(attempts) - int(locked is not None) != p.get("verified", 0) or bool(
        p.get("pending")
    ) != (locked is not None):
        raise ValueError("count")
    return list(attempts.values())


def display(data):
    h, p, c = data["health"], data["progress"], data["groups"]
    rows = audit(p)
    status = {
        "waiting-input": "等待空闲",
        "running": "运行中",
        "blocked": "暂停复核",
        "idle": "等待本机确认",
        "stopped": "已停止",
    }.get(h.get("phase"), "未启动")
    if h and not 0 <= data["age"] < 15:
        status = "心跳过期"
    phase = p.get("phase", "")
    phase = {
        "read": "识别当前群",
        "listening": "监听",
        "list": "列表定位",
        "search": "定位搜索框",
        "query": "核实搜索结果",
        "draft": "核实固定草稿",
        "draft-check": "检查中断后的测试草稿",
        "search-check": "重新核对搜索结果",
        "blocked-draft-check": "草稿待核对",
        "reserved": "已锁定编号",
        "checking": "核对气泡",
        "verified": "已核对",
        "confirm": "复核画面",
        "defer": "暂缓当前群",
        "ready": "加载中",
        "drained": "安全暂停",
    }.get(phase, phase)
    lines = [
        f"收发联调    {status}    {phase}    B 核对 {p.get('verified', 0)}/9    读群 {c.get('reads', 0)} 次",
        (f"心跳 {data['age']} 秒" if h else "等待启动")
        + f"    切群 {c.get('switches', 0)}    未读优先 {c.get('unread', 0)}    暂缓 {c.get('deferrals', 0)}    进程重启 {h.get('restarts', 0)}    超时 {h.get('stall', 0)}",
        f"历史缺口 {c.get('gaps', 0)}    待核对 {c.get('review', 0)}    OCR 峰值 {c.get('maxOcrMB', 0)} MB    当前进程 CPU 时间 {c.get('cpuTenths', 0) / 10:.1f} 秒",
    ]
    lines.append(
        h.get("reason")
        or p.get("issue")
        or (
            "编号已锁定，只核对不重发"
            if p.get("pending")
            else ("实发额度已用完，继续巡检" if h.get("phase") == "running" else "实发额度已用完")
            if p.get("verified") == 9
            else "仅允许 38–46 固定短句，模型建议不会发送"
        )
    )
    groups = []
    for g in (1, 2, 3):

        def count(k, index=g):
            return c.get(k, [0] * 4)[index]

        verified = sum(1 for x in rows if x["group"] == g and x.get("ok"))
        echoes = sum(c.get("echo", [0] * 9)[i] for i in range(9) if (i + 2) % 3 + 1 == g)
        groups.append(
            [
                NAMES[g],
                f"{verified}/3",
                echoes,
                count("visits"),
                count("observed"),
                count("fresh"),
                count("mentions"),
                count("humans"),
                count("due"),
                ["静默", "等待", "提及", "超时", "人工接手", "待核", "回看", "人工处理"][
                    count("judges")
                ],
                ["无", "生成中", "已就绪", "服务异常", "待核", "已过期"][count("previews")],
            ]
        )
    routes = data.get("metrics", {}).get("routes", {})
    label = {"list": "列表", "current": "当前群", "search": "搜索", "fallback-search": "改用搜索"}
    messages = [
        [
            x["number"],
            NAMES[x["group"]],
            label.get(routes.get(str(x["number"])), "—"),
            x["at"][11:19],
            x.get("ok", "")[11:19] or "待核对",
            "已回读" if c.get("echo", [0] * 9)[x["number"] - 38] else "待回读",
            "—" if x["wait"] is None else f"{x['wait']:.2f} 秒",
        ]
        for x in rows
    ]
    return lines, groups, messages


HEADERS = [
    ("测试群", "核对", "回读", "巡检", "可见", "新增", "提及", "人工", "超时", "判断", "预演"),
    ("编号", "发送群", "定位", "尝试时间", "B 本机核对", "监听回读", "上次核对后等待"),
]


def save(data):
    lines, groups, rows = display(data)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>北极星 · B 收发联调</title>
<style>body{font:16px/1.6 Microsoft YaHei,sans-serif;max-width:1060px;margin:38px auto;color:#15374c;background:#f3f7fa}
table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:10px;border-bottom:1px solid #dae5e7}
th{background:#00716e;color:white}h1{font-size:25px}h2{font-size:19px}p{margin:8px 0}</style><h1>北极星 · 企业微信收发联调 0.17.1</h1>"""
    h = data.get("health", {})
    p = data.get("progress", {})
    receipts = sum(data["groups"].get("echo", []))
    if p.get("verified") == 9 and not p.get("pending") and receipts == 9:
        html += '<p style="padding:12px;background:#d8f5eb;color:#00594b">9 个编号均已在 B 核对并回读，各群 3 条。发送额度已用完。</p>'
    html += "".join("<p>" + escape(line) + "</p>" for line in lines)
    if h.get("version"):
        html += f"<p>当前模块 {escape(str(h['version'])[:12])}　·　回退 {int(h.get('rollbacks', 0))} 次</p>"
    m = data.get("metrics")
    if m:
        saved = audit(data["progress"])
        waits = [x["wait"] for x in saved if x["wait"] is not None]
        if waits:
            html += f"<p>核对后至下一次尝试的最短间隔 {min(waits):.2f} 秒，最长 {max(waits):.2f} 秒。</p>"
        warn = m["skipped"] or m["invalid"] or m["verified"] != sum("ok" in x for x in saved)
        if warn:
            html += '<p style="color:#b42d13">日志不完整或与编号记录不一致。请刷新并复核。</p>'
        html += f"""<h2>运行质量</h2>
        <p>从首次到末次读群跨 {m["seconds"]} 秒，共 {m["count"]} 次，完整覆盖三个群 {m["rounds"]} 轮。
        期间输入暂停 {m["pauses"]} 次，异常重启 {m["restarts"]} 次，暂停待复核 {m["blocked"]} 次，暂缓 {m["defers"]} 次。</p>
        <p>相邻读群最长间隔 {m["maxRead"]} 秒。分群最长回访间隔依次为 {"、".join(map(str, m["maxGroup"]))} 秒，包含暂停时间。</p>
        <p>最近一次启动后采样跨 {m["idleSeconds"]} 秒，完整覆盖 {m["idleRounds"]} 轮。三个群最长回访间隔依次为 {"、".join(map(str, m["idleMaxGroup"]))} 秒。少于两次读数的群显示 0。</p>
        <p>工作进程内存最近 {m["lastCoreMB"]} MB，峰值 {m["coreMB"]} MB。识别进程内存最近 {m["lastOcrMB"]} MB，峰值 {m["ocrMB"]} MB。</p>"""
        if m["verified"] == 9:
            html += f"""<p>额度用完后巡检 {m["after"]} 次，覆盖 {m["afterRounds"]} 轮。额外进入搜索、草稿或发送步骤 {m["extraActions"]} 次。最近连续时段 {m["continuousSeconds"]} 秒，覆盖 {m["continuousRounds"]} 轮。
            每轮须读过全部三个群。暂停、重新启动或两次采样相隔超过 60 秒时，连续时长重新计算。</p>"""
    tests = data.get("scenarios", {})
    if tests.get("ok") and tests.get("revision") and tests.get("revision") == h.get("version"):
        html += "<h2>B 隔离回归</h2>"
        html += f"""<p>当前安装包的业务模块通过 {int(tests["regression"])} 项回归，跳过 {int(tests["skipped"])} 项。另运行 {int(tests["rules"])} 次规则检查、{int(tests["products"])} 项商品和异常检查，已验证人工介入后丢弃迟到的建议。这些检查使用合成数据，不计入群实发。</p>"""
    for title, header, table in zip(("分群状态", "实发记录"), HEADERS, (groups, rows), strict=True):
        html += (
            "<h2>"
            + title
            + "</h2><table><tr>"
            + "".join("<th>" + key + "</th>" for key in header)
            + "</tr>"
        )
        for row in table:
            html += "<tr>" + "".join("<td>" + escape(str(x)) + "</td>" for x in row) + "</tr>"
        html += "</table>"
    html += "<p>核对为 B 发送后两次确认本机气泡。回读为监听模块另行识别到的不同编号。接收端送达需另行确认。</p>"
    html += (
        "<p>快照生成于 "
        + datetime.now().isoformat(timespec="seconds")
        + "</p><h2>最近操作</h2><ol>"
    )
    for t in data["steps"][-24:]:
        html += (
            "<li>"
            + escape(
                "  ".join(
                    str(t.get(k, ""))
                    for k in ("at", "phase", "reason", "target", "strategy", "issue")
                )
            )
            + "</li>"
        )
    html += "</ol></html>"
    OUT.mkdir(exist_ok=True, parents=True)
    for name, txt in [
        ("summary.json", json.dumps(data, ensure_ascii=False, indent=2)),
        ("report.html", html),
    ]:
        tmp = OUT / (name + "." + str(os.getpid()) + ".tmp")
        tmp.write_text(txt, encoding="utf8")
        tmp.replace(OUT / name)


def window(root):
    import tkinter as tk
    from tkinter import ttk

    top = tk.Toplevel(root)
    top.title("北极星   /   收发联调    v0.17.1")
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
    for row, cols in enumerate(HEADERS):
        table = ttk.Treeview(top, columns=cols, show="headings", height=3 if not row else 9)
        for j, col in enumerate(cols):
            table.heading(col, text=col)
            table.column(
                col, width=136 if j == 0 and not row else 71 if not row else 140, anchor="center"
            )
        table.pack(fill="both", expand=True, padx=16, pady=8)
        tables.append(table)
    q = queue.Queue()
    pending = set()

    def submit(key):
        if key in pending:
            return
        pending.add(key)

        def work():
            try:
                q.put((key, call("status" if key == "report" else key, full=key == "report"), None))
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
                lines, groups, rows = display(d)
                if key == "report":
                    save(d)
                    os.startfile(OUT / "report.html")
                    msg.set("已生成本次巡检报告。")
                    continue
                for lb, text in zip(labels, lines, strict=True):
                    lb.configure(text=text)
                for table, items in zip(tables, (groups, rows), strict=True):
                    table.delete(*table.get_children())
                    for item in items:
                        table.insert("", "end", values=item)
                msg.set(
                    "B 端气泡核对与监听回读分别统计。关闭此窗口不会终止 B 测试。"
                    if key == "status"
                    else "已提交 " + key + "，请核实运行状态。"
                )
            except (OSError, IndexError, KeyError, ValueError, TypeError):
                msg.set("编号、顺序或状态不一致，请检查。")
        top.after(400, receive)

    def refresh():
        submit("status")
        top.after(5000, refresh)

    for text, key in [
        ("暂停", "hold"),
        ("继续", "resume"),
        ("空闲更新", "reload"),
        ("回退", "rollback"),
        ("报告", "report"),
        ("停止全部", "stop"),
    ]:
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
    data = call(sys.argv[1] if len(sys.argv) > 1 else "status")
    save(data)
    for line in display(data)[0]:
        print(line)
    print(OUT / "report.html")
