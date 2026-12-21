"""A companion for the armed B lab. No access to A's chat clients."""

import base64
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime
from html import escape
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "local/deployment"))
sys.path.insert(0, str(BASE / "desktop/lab16"))
import station_a
from soak import audit

OUT = BASE / "local/diagnostics/v0161"
PREFIX = r'cd /d "%ProgramData%\Polaris-B\AutoIM\Reader15" && ..\runtime\python.exe -I -B -X utf8 '
OPS = ("status", "stop", "hold", "resume", "reload", "rollback")
REMOTE = r"""
from pathlib import Path
import json,time,os,uuid
root=Path(os.environ['ProgramData'])/'Polaris-B'/'Lab16'
def read(f):
    try:return json.loads((root/f).read_text('utf-8-sig'))
    except (OSError,ValueError):return {}
h=read('run/health.json')
p=read('run/progress.json')
age=round(time.time()-(root/'run/health.json').stat().st_mtime,2) if h else -1
ack=None
if op!='status':
    if op not in ('hold','resume','reload','rollback','stop') or age<0 or age>15 or not h.get('armed'):
        raise ValueError('not armed or stale')
    f=root/'control/request.json'
    queued=read('control/request.json')
    if op!='stop' and queued and queued.get('session')==h['session'] and queued.get('id')!=h.get('seen'):
        raise ValueError('previous command pending')
    ack=uuid.uuid4().hex
    tmp=f.with_suffix('.'+ack+'.tmp')
    tmp.write_text(json.dumps(dict(op=op,session=h['session'],id=ack)),'utf8')
    tmp.replace(f)
def tail(name):
    f=root/'run'/(name+'.jsonl')
    if not f.is_file():return []
    with f.open('rb') as stream:
        stream.seek(max(0,f.stat().st_size-12000))
        data=stream.read().splitlines()
    result=[]
    for line in data[-(80 if name=='manager' else 20):]:
        try:result.append(json.loads(line))
        except ValueError:pass
    return result
print(json.dumps(dict(ack=ack,health=h,progress=p,age=age,soak=read('run/soak.json'),
    checks={k:read('results/'+k+'.json') for k in ('rules','ocr','corrected','bubbles','faults')},
    reruns=[v for v in (read('results/'+k+'.running.json') for k in ('rules','ocr','corrected','bubbles'))
            if v and 0<=time.time()-v.get('at',0)<60],
    issues=len(list((root/'run').glob('issue-*.bin'))),trace=tail('trace'),manager=tail('manager')),ensure_ascii=True))
"""


def call(op="status"):
    if op not in OPS:
        raise ValueError("action")
    command = ("op=" + repr(op) + "\n" + REMOTE).encode()
    return json.loads(station_a.ssh(PREFIX + "-", command, timeout=14))


def stage():
    """Upload only the locally built, fixed-function worker to a content-addressed slot."""
    data = (BASE / "build/Lab16/Core.exe").read_bytes()
    sig = hashlib.sha256(data).hexdigest()
    if (BASE / "build/Lab16/active.txt").read_text("ascii").strip() != sig:
        raise ValueError("rebuild first")
    src = r"""
from pathlib import Path
import os,base64,hashlib,subprocess,uuid
base=Path(os.environ['ProgramData'])/'Polaris-B'/'Lab16'
path=base/'versions'/(digest+'.exe')
payload=base64.b64decode(blob)
if hashlib.sha256(payload).hexdigest()!=digest:raise ValueError('hash')
if not path.exists():
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_bytes(payload);tmp.rename(path)
if path.read_bytes()!=payload:raise ValueError('slot')
subprocess.run([str(path),'--self-test'],check=True,timeout=12,capture_output=True)
target=base/'control/candidate.txt'
tmp=target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
tmp.write_text(digest,'ascii');tmp.replace(target)
print(digest)
"""
    raw = (
        "digest=" + repr(sig) + ";blob=" + repr(base64.b64encode(data).decode()) + "\n" + src
    ).encode()
    got = station_a.ssh("python -B -", raw, timeout=30).strip()
    if got != sig:
        raise ValueError("publish")
    return {"staged": sig}


def promote():
    """Pin only an already loaded and proven worker as the next startup version."""
    sig = (BASE / "build/Lab16/active.txt").read_text("ascii").strip()
    if hashlib.sha256((BASE / "build/Lab16/Core.exe").read_bytes()).hexdigest() != sig:
        raise ValueError("rebuild first")
    src = r"""
from pathlib import Path
import os,json,time,hashlib,uuid
base=Path(os.environ['ProgramData'])/'Polaris-B'/'Lab16'
ctl=base/'control'
def snapshot(name):
    f=base/'run'/(name+'.json')
    if not 0 <= time.time()-f.stat().st_mtime <= 20:
        raise ValueError('stale')
    return json.loads(f.read_text('utf-8-sig'))
h=snapshot('health')
p=snapshot('progress')
if (not h['armed'] or h['testing'] or h['phase']!='running' or h['requested'] or p['pending']
    or h['worker']!=p['pid'] or not h['worker'] or h['version']!=digest
    or p['phase'] not in ('cooldown','verified','dry-ok','passive-ok')
    or (ctl/'candidate.txt').read_text('ascii').strip()!=digest
    or hashlib.sha256((base/'versions'/(digest+'.exe')).read_bytes()).hexdigest()!=digest):
    raise ValueError('worker not verified at a safe point')
def put(name,data):
    tmp=ctl/(uuid.uuid4().hex+'.tmp')
    tmp.write_text(data,encoding='ascii')
    tmp.replace(ctl/name)
old=(ctl/'active.txt').read_text('ascii').strip()
if old!=digest:
    put('previous.txt',old)
    put('active.txt',digest)
print((ctl/'active.txt').read_text('ascii').strip())
"""
    result = station_a.ssh("python -B -", ("digest=" + repr(sig) + "\n" + src).encode(), timeout=15)
    if result.strip() != sig:
        raise ValueError("pin failed")
    return {"active": sig}


def replay():
    for suite in ("rules", "ocr", "corrected", "bubbles"):
        raw = station_a.ssh(PREFIX + "..\\..\\Lab16\\bench.py " + suite, timeout=650)
        if not json.loads(raw)["done"]:
            raise ValueError(suite)
    return call()


NAMES = ("", "北极星测试群", "北极星测试群2", "北极星测试群3")
PHASES = {
    "idle": "等待 B 启动",
    "blocked": "已暂停",
    "stopped": "已停止",
    "running": "运行中",
    "waiting-input": "等待原企微窗口空闲",
    "recheck-draft": "复核原草稿",
    "ready": "准备就绪",
    "list": "列表定位",
    "query": "搜索结果",
    "recheck-query": "复核搜索结果",
    "recheck-clear": "复核演练草稿已清空",
    "search": "定位搜索框",
    "verified": "核对完成",
    "draft": "检查草稿",
    "checking": "核对气泡",
    "cooldown": "等待间隔",
    "target": "核对目标",
    "reserved": "编号已锁定",
    "dry-draft": "输入演练",
    "clear": "清除演练草稿",
    "dry-ok": "演练通过",
    "passive-ok": "只读巡检",
    "complete": "演练结束",
    "drained": "切换版本",
}


def rows(data):
    p = data["progress"]
    for row in audit(p):
        yield (
            str(row["n"]).zfill(2),
            NAMES[row["group"]],
            ("列表" if row["route"] == "list" else "搜索"),
            row["attempt"][11:19],
            row.get("check", "")[11:19] or "未核实，不重发",
            "—" if row["gap"] is None else f"{row['gap']:.2f} 秒",
        )


def lines(data):
    h, p, s, c = data["health"], data["progress"], data["soak"], data["checks"]
    status = PHASES.get(h.get("phase"), "未启动")
    if data["age"] > 15 or (h and data["age"] < 0):
        status = "心跳超时，等待重连"
    phase = p.get("phase", "")
    if phase.startswith("blocked-"):
        phase = "暂停于" + PHASES.get(phase[8:], phase[8:])
    yield f"B 工位  ·  {status}    {PHASES.get(phase, phase)}    本机核对 {p.get('verified', 0)}/30    实机演练 {p.get('dry', 0)}/500"
    yield f"心跳 {data['age']} 秒    本次进程重启 {h.get('restarts', 0)} 次    更新 {h.get('updates', 0)} 次    回退 {h.get('rollbacks', 0)} 次    诊断 {data['issues']} 份"
    yield f"规则 {c['rules'].get('rules', {}).get('passed', '—')}/10000    单行 {c['ocr'].get('exact', '—')}/2000    复读 {c['corrected'].get('exact', '—')}/2000    气泡 {c['bubbles'].get('passed', '—')}/200"
    soak_status = {
        "active": "巡检中",
        "interrupted": "中断",
        "blocked": "未通过",
        "finished": "已完成",
        "starting": "启动中",
    }.get(s.get("state"), "")
    if s.get("state") == "active" and (
        h.get("mode") != "passive"
        or not h.get("bench")
        or h.get("phase") != "running"
        or data["age"] > 15
        or time.time() - s.get("at", 0) > 50
    ):
        soak_status = "上次记录，未确认仍在运行"
    yield (
        "稳定性  "
        + s.get("label", "待实机演练通过")
        + f"    已计时 {int(s.get('elapsed', 0))} 秒    巡检 {s.get('readings', 0)} 次    "
        + soak_status
    )
    info = h.get("reason", "") or p.get("issue", "")
    if h.get("phase") == "waiting-input" and h.get("foreground") is False:
        info = "等待原企业微信窗口回到前台，空闲 15 秒后复核"
    if p.get("pending"):
        info = "该编号已锁定，只核对结果，不重发。" + info
    if not info and data.get("reruns"):
        r = data["reruns"][-1]
        info = f"正在回放 {r['mode']}，进度 {r.get('total', 0)}。上方展示最近一次完整结果。"
    if not info and p.get("verified") == 30:
        info = "30 个实发编号已用完。后续演练与稳定性巡检均不发送。"
    yield info or "每群限 10 条，核对后至少等 30 秒。接收端由群成员核对。"


def details(data):
    audited = audit(data["progress"])
    counts = [
        sum(row["group"] == group and "check" in row for row in audited) for group in (1, 2, 3)
    ]
    gaps = [row["gap"] for row in audited if row["gap"] is not None]
    yield "　".join(f"{g}群 {n}/10" for g, n in zip("一二三", counts))
    methods = [
        sum(r["route"] == name and "check" in r for r in audited) for name in ("list", "search")
    ]
    yield f"列表定位 {methods[0]}/15，搜索定位 {methods[1]}/15。"
    if gaps:
        yield f"从上次核对至下次尝试，最短等待 {min(gaps):.3f} 秒。"
    yield "核对依据为 B 端当前群、输入框清空及两次右侧气泡核对。接收端送达需另行确认。"
    yield "实机演练每轮五项，依次核实定位、切群、空输入框、固定草稿和清除结果。"
    checks = data["checks"]
    f = checks.get("faults", {})
    r = checks["rules"]
    if f.get("done"):
        yield f"故障检查 {sum(f['checks'].values())}/{f['faults']}，隔离用例通过 {f['tests']} 项，失败清单 {len(f['failed'])} 项。"
    if r.get("done"):
        yield f"基准回放通过 {r['baseline'] + checks['bubbles'].get('passed', 0)}/500，独立档案检查 {sum(r['archive'].values())}/13。"
    yield "规则、单行、复读及气泡为合成样本。复读用于比较重复数字识别效果，未接管正式库存查询。"
    s = data["soak"]
    if s:
        yield f"稳定性累计 {int(s.get('active', 0))} 秒，回放 {s.get('jobs', 0)} 轮，异常 {s.get('errors', 0)} 次，中断 {s.get('interruptions', 0)} 次。"


def milestones(data):
    events = {
        "input": "输入活动，暂停等待空闲",
        "restart": "进程自动重启",
        "rollback": "工作模块回退",
        "bad-version": "拒绝未通过检查的更新",
        "reload": "工作模块更新",
        "paused": "暂停",
        "stop": "停止",
        "soak": "启动只读巡检",
        "launch": "启动工作进程",
    }
    messages = {
        "blocked-draft D-draft": "未确认草稿全文，尚未点击发送",
        "blocked-clear E-not_empty": "演练草稿仍在，未清空",
        "检测到人工操作": "收到系统输入事件",
    }
    for item in data.get("manager", []):
        kind = item.get("kind")
        if kind not in events:
            continue
        reason = (
            item.get("reason", "") if kind in ("paused", "restart", "stop", "bad-version") else ""
        )
        if reason == "已关闭":
            continue
        yield item["at"][11:19] + "　" + events[kind] + "　" + messages.get(reason, reason)


def save(data):
    OUT.mkdir(parents=True, exist_ok=True)
    head = "".join("<p>" + escape(x) + "</p>" for x in lines(data))
    table = "".join(
        "<tr>" + "".join("<td>" + escape(x) + "</td>" for x in row) + "</tr>" for row in rows(data)
    )
    report = (
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>北极星 · B 实机联调</title>
<style>body{font:16px/1.55 "Microsoft YaHei",sans-serif;max-width:1000px;margin:40px auto;color:#163847;background:#f4f8fa}
h1{font-size:26px}table{width:100%;background:white;border-collapse:collapse}th,td{text-align:left;padding:9px;border-bottom:1px solid #dce9e8}
th{background:#06675f;color:white}p:first-of-type{font-size:21px;color:#006e69}code{font-size:13px}</style>
<h1>北极星 · B 实机联调  v0.16.1</h1>"""
        + head
        + "<h2>核对说明</h2>"
        + "".join("<p>" + escape(x) + "</p>" for x in details(data))
        + "<h2>逐条实发记录</h2><table><thead><tr>"
        + "".join(
            "<th>" + key + "</th>"
            for key in ("编号", "群名", "方式", "尝试", "本机核对", "等待时间")
        )
        + "</tr></thead><tbody>"
        + table
        + "</tbody></table>"
    )
    report += (
        "<h2>近期运行记录</h2><ol>"
        + "".join("<li>" + escape(x) + "</li>" for x in milestones(data))
        + "</ol>"
    )
    report += (
        "<p>生成时间 "
        + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        + "　此报告为快照，调试中心连接时刷新。</p></html>"
    )
    for name, text in [
        ("report.html", report),
        ("summary.json", json.dumps(data, ensure_ascii=False, indent=2)),
    ]:
        tmp = OUT / (name + "." + str(os.getpid()) + ".tmp")
        tmp.write_text(text, encoding="utf8")
        tmp.replace(OUT / name)
    return OUT / "report.html"


def window(parent):
    import tkinter as tk
    from tkinter import ttk

    top = tk.Toplevel(parent)
    top.title("北极星  /  B 实机测试中心  v0.16.1")
    top.geometry("945x690")
    top.configure(bg="#f3f7f8")
    labels = []
    for i in range(5):
        label = tk.Label(
            top,
            bg="#163847" if not i else "#f3f7f8",
            fg="white" if not i else "#205253",
            font=("Microsoft YaHei UI", 14 if not i else 10, "bold" if not i else "normal"),
            anchor="w",
            padx=20,
            pady=12 if not i else 5,
        )
        label.pack(fill="x")
        labels.append(label)
    bar = tk.Frame(top, bg="#f3f7f8")
    bar.pack(fill="x", padx=18, pady=12)
    info = tk.StringVar(value="正在读取 B 状态。关闭窗口不会终止 B 任务。")
    tk.Label(top, textvariable=info, fg="#815200", bg="#f3f7f8", anchor="w", padx=20).pack(fill="x")
    cols = ("编号", "测试群", "方式", "尝试时间", "本机核对", "距上次核对")
    table = ttk.Treeview(top, columns=cols, show="headings")
    for col, width in zip(cols, (60, 180, 90, 125, 165, 140)):
        table.heading(col, text=col)
        table.column(col, width=width, anchor="center")
    table.pack(fill="both", expand=True, padx=20, pady=12)
    q = queue.Queue()
    pending = set()

    def submit(op):
        if op in pending:
            return
        pending.add(op)

        def task():
            try:
                q.put((op, replay() if op == "replay" else call(op), None))
            except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as ex:
                q.put((op, None, type(ex).__name__))

        threading.Thread(target=task, daemon=True).start()

    def refresh():
        submit("status")
        top.after(5000, refresh)

    def receive():
        while not q.empty():
            op, data, err = q.get()
            pending.discard(op)
            if err:
                info.set("连接或操作未完成 · " + err + "，请核对 B 心跳及授权。")
                continue
            try:
                save(data)
                for label, text in zip(labels, lines(data)):
                    label.configure(text=text)
                for row in rows(data):
                    if table.exists(row[0]):
                        table.item(row[0], values=row)
                    else:
                        table.insert("", "end", iid=row[0], values=row)
                if op != "status":
                    info.set(
                        "回放已完成"
                        if op == "replay"
                        else "已提交 " + op + "，请核对 B 的运行状态。"
                    )
            except (ValueError, KeyError, OSError):
                info.set("时间、编号或本地报告异常，请核对。")
        top.after(400, receive)

    for title, op in [
        ("暂停", "hold"),
        ("继续", "resume"),
        ("空闲更新", "reload"),
        ("回退", "rollback"),
        ("离线回放", "replay"),
        ("报告", "report"),
        ("停止全部", "stop"),
    ]:
        tk.Button(
            bar,
            text=title,
            relief="flat",
            bg="#a73333" if op == "stop" else "#006e69",
            fg="white",
            font=("Microsoft YaHei UI", 10),
            padx=12,
            pady=4,
            command=lambda k=op: (
                os.startfile(OUT / "report.html")
                if k == "report" and (OUT / "report.html").is_file()
                else submit(k if k != "report" else "status")
            ),
        ).pack(side="left", padx=4)
    refresh()
    receive()
    return top


if __name__ == "__main__":
    key = sys.argv[1] if len(sys.argv) > 1 else "status"
    if key == "promote":
        print(promote())
    elif key == "stage":
        print(stage())
    else:
        x = replay() if key == "replay" else call(key)
        print("\n".join(lines(x)))
        print(save(x))
