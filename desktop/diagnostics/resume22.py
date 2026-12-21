"""A-side finish step for a previously staged and tested purchase worker."""

import ast
import hashlib
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def action(op):
    if op not in ("verify", "stage", "regress", "promote"):
        raise ValueError(op)
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    proc = subprocess.run(
        [str(exe), "-B", str(ROOT / "desktop/lab22/deploy.py"), op],
        cwd=ROOT, capture_output=True, timeout=370, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if proc.returncode and (op != "verify" or proc.returncode != 1 or not proc.stdout):
        raise RuntimeError("核验未完成。请检查 B 的网络和运行状态。")
    result = ast.literal_eval(proc.stdout.decode("utf8").strip())
    if (result.get("incompatible") or
        not all(result.get(k) for k in ("manager","reader")) or
        (op!="verify" and not all(result.get(k) for k in ("core","staged","scenarios")))):
        raise RuntimeError("B 的文件与本地安装包不同，未切换版本。")
    return result


def finish(call, revision, check=action, wait=time.sleep, attempts=32):
    """Never start, arm, resume a held manager, or alter the website queue."""
    before = check("verify")
    if not all(before.get(k,True) for k in ("core","staged","scenarios")):
        d = call("status", full=False)
        h = d["health"]
        if not (h.get("armed") and 0 <= d["age"] <= 12 and h.get("phase") == "running"
                and not h.get("requested") and not d.get("progress",{}).get("pending")):
            raise RuntimeError("请先在 B 打开进货通知，保持企微测试群在前台。")
        check("stage")
        check("regress")
        before=check("verify")
        if not all(before.get(k) for k in ("core","staged","scenarios")):
            raise RuntimeError("核验 B 的四行模板模块失败。")
    if before["active"]:
        return "B 已配置此版本。请在进货通知页刷新，核对设备是否在线。"
    sent = False
    for i in range(attempts):
        if i:
            wait(3)
        d = call("status", full=False)
        h, p, test = d["health"], d["progress"], d["scenarios"]
        if not (test.get("revision") == revision and test.get("ok") and test.get("sendCount") == 0):
            raise RuntimeError("该版本未通过 B 的离线测试，未更新。")
        if not h.get("armed") or not 0 <= d["age"] <= 12 or h.get("phase") in ("blocked","stopped"):
            raise RuntimeError("请先在 B 打开进货通知，保持企微测试群在前台。")
        if h.get("requested") or p.get("pending") or h.get("phase") != "running":
            continue
        if h.get("version") != revision:
            if not sent:
                call("reload", full=False)
                sent = True
            continue
        if (h.get("testing") or not p.get("dry") or not h.get("worker") or
                h["worker"] != p.get("pid") or d.get("notices", {}).get("version") != "0.25.1"):
            continue
        if check("promote")["active"] and check("verify")["active"]:
            return "B 进货模块已核验，重启后仍使用本版。未改变网站的暂停状态。"
        break
    raise RuntimeError("尚未通过运行检查。保持 B 的测试群前台可见，稍后重试。")


def start(parent):
    import queue
    import threading
    from tkinter import messagebox
    if __package__:
        from . import lab19
    else:
        import lab19

    if getattr(parent, "_updating22", False):
        return
    if not messagebox.askokcancel(
        "核验 B 进货模块",
        "仅在 B 已启动进货常驻窗口时更新已安装的模块。请先确认网站发送队列已暂停、企微在测试群且草稿为空。\n"
        "将安装通知中心和搜索定位模块、运行离线检查并核验版本，约需几分钟。不会恢复发送队列。",
        parent=parent,
    ):
        return
    parent._updating22 = True
    previous=parent.title()
    parent.title("正在核验进货模块，请保持窗口打开")
    result = queue.Queue()

    def run():
        try:
            revision = hashlib.sha256((ROOT / "build/Lab19/Core.exe").read_bytes()).hexdigest()
            result.put((True, finish(lab19.call, revision)))
        except Exception as e:
            safe = str(e) if isinstance(e, RuntimeError) and str(e).startswith(("核验","B 的","请先","此版本","尚未")) else "B 未连接或检查未通过，请核对网络和进货窗口。"
            result.put((False, safe))

    def receive():
        if result.empty():
            parent.after(400, receive)
            return
        parent._updating22 = False
        parent.title(previous)
        ok, text = result.get()
        (messagebox.showinfo if ok else messagebox.showwarning)("B 进货模块", text, parent=parent)

    threading.Thread(target=run, daemon=True).start()
    receive()
