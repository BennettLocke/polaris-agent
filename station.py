"""Computer B. Python stdlib bootstrap, fixed revision, independent environment per version."""

import argparse
import contextlib
import datetime as dt
import getpass
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT = Path(os.getenv("LOCALAPPDATA", Path.home())) / "Polaris" / "station"
GIT = "https://gitee.com/b945582097/polaris-client.git"


def valid_sha(value):
    if not re.fullmatch("[a-f0-9]{40}", value):
        raise ValueError("需要经过确认的完整 40 位 Git 提交号")
    return value


def current(home):
    file = home / "active.json"
    if file.is_file():
        result = json.loads(file.read_text("utf-8"))
        valid_sha(result["active"])
        if result["previous"]:
            valid_sha(result["previous"])
        return result
    return {"active": None, "previous": None}


def switch(home, target, check):
    valid_sha(target)
    old = current(home)
    if not check():
        raise RuntimeError("候选版本检查失败，未切换")
    if old["active"] != target:
        tmp = home / "next.json"
        tmp.write_text(json.dumps({"active": target, "previous": old["active"]}), "utf-8")
        os.replace(tmp, home / "active.json")


@contextlib.contextmanager
def stopped(data):
    data.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(data / "instance.sqlite3", timeout=0)
    try:
        try:
            db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as err:
            raise RuntimeError("运行实例仍在线，请先停止服务") from err
        yield
    finally:
        db.close()


def snapshot(data, commit):
    db = data / "polaris.sqlite3"
    if not db.exists():
        return None
    backups = data / "backups"
    backups.mkdir(exist_ok=True)
    snap = backups / f"station-{time.time_ns()}.sqlite3"
    with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as src:
        if src.execute("SELECT count(*) FROM tasks WHERE status='sending'").fetchone()[0]:
            raise RuntimeError("存在发送结果未核对的任务，请用当前版本启动并核对")
        with contextlib.closing(sqlite3.connect(snap)) as out:
            src.backup(out)
            if out.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("备份失败")
            meta = {
                "schema": out.execute("pragma user_version").fetchone()[0],
                "commit": commit,
                "tasks": out.execute("SELECT count(*) FROM tasks").fetchone()[0],
                "receipts": out.execute("SELECT count(*) FROM receipts").fetchone()[0],
                "created": int(time.time()),
            }
    with snap.open("rb") as file:
        meta["sha256"] = hashlib.file_digest(file, "sha256").hexdigest()
    snap.with_suffix(".json").write_text(json.dumps(meta, indent=2), "utf-8")
    return snap


def doctor(home, port=8716):
    with socket.socket() as sock:
        sock.settimeout(1)
        available = sock.connect_ex(("127.0.0.1", port)) != 0
    return {
        "system": platform.system(),
        "python": platform.python_version(),
        "python_supported": (3, 12) <= sys.version_info[:2] < (3, 15),
        "git": bool(shutil.which("git")),
        "ssh_client": bool(shutil.which("ssh")),
        "free_GiB": shutil.disk_usage(home if home.exists() else ROOT).free // 2**30,
        "port": port,
        "port_free": available,
        **current(home),
    }


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def python_path(folder):
    return folder / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def prepare(folder, target, agent):
    if not folder.exists():
        folder.mkdir(parents=True)
        archive = folder / "source.zip"
        git("archive", "--format=zip", "-o", str(archive), valid_sha(target))
        with zipfile.ZipFile(archive) as source:
            source.extractall(folder)
        archive.unlink()
        (folder / "RELEASE").write_text(target, "ascii")
    if not (folder / "RELEASE").exists() or (folder / "RELEASE").read_text("ascii") != target:
        raise RuntimeError("版本目录不完整")
    uv = shutil.which("uv") or ROOT / ".tools" / "uv" / "bin" / "uv.exe"
    if not Path(uv).exists():
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--target",
                str(ROOT / ".tools" / "uv"),
                "--only-binary=:all:",
                "uv==0.14.0",
            ],
            check=True,
        )
    command = [str(uv), "sync", "--locked", "--no-dev", "--python", sys.executable]
    if agent:
        command.extend(["--extra", "agent"])
    subprocess.run(command, cwd=folder, check=True)


def verify(folder, snap, data):
    with tempfile.TemporaryDirectory() as tmp:
        args = [str(python_path(folder)), "-m", "polaris.selfcheck"]
        if snap:
            isolated = Path(tmp)
            shutil.copyfile(snap, isolated / "polaris.sqlite3")
            if (data / "local-skills").exists():
                for name in ("config.yaml", "manifest.yaml", "SKILL.md"):
                    for file in (data / "local-skills").glob("*/" + name):
                        dest = isolated / file.relative_to(data)
                        dest.parent.mkdir(exist_ok=True, parents=True)
                        shutil.copyfile(file, dest)
            args.append(str(isolated))
        process = subprocess.run(
            args, cwd=folder, timeout=90, capture_output=True, text=True, check=False
        )
        if process.returncode != 0:
            return False
        result = json.loads(process.stdout)
        if (
            snap
            and json.loads(snap.with_suffix(".json").read_text("utf-8"))["schema"]
            > result["schema"]
        ):
            raise RuntimeError("数据库不兼容，保留原版本和备份")
        return result["offline"]


def activate(args, home, data):
    old = current(home)
    action = args.action
    if action == "rollback":
        target = old["previous"]
        if not target:
            raise ValueError("没有上一版记录")
    else:
        target = valid_sha(args.commit or git("rev-parse", "HEAD"))
        if action == "update" and not args.commit:
            raise ValueError("更新需要指定 --commit")
        if action == "install" and old["active"] and target != old["active"]:
            raise ValueError("已有安装记录，请使用 update 指定提交")
        if git("remote", "get-url", "origin") not in {
            GIT,
            GIT[:-4],
            "git@gitee.com:b945582097/polaris-client.git",
        }:
            raise ValueError("请在北极星仓库目录中执行")
        if action == "update":
            git("fetch", "origin", "master")
        git("merge-base", "--is-ancestor", target, "origin/master")
    print("当前版本", old["active"] or "未安装", "目标版本", target)
    if old["active"] and old["active"] != target and not args.confirm:
        print("请核对以上提交号，确认后在命令末尾添加 --confirm")
        return
    folder = home / "versions" / target
    with stopped(data):
        snap = snapshot(data, old["active"])
        if action != "rollback" and old["active"] != target:
            prepare(folder, target, args.agent)
        switch(home, target, lambda: verify(folder, snap, data))
        print("安装与重启检查通过", target, "。执行 station.cmd start 启动。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "doctor",
            "install",
            "update",
            "rollback",
            "start",
            "stop",
            "backup",
            "diagnose",
            "check",
        ],
    )
    parser.add_argument("--home", type=Path, default=DEFAULT)
    parser.add_argument("--port", type=int, default=8716)
    parser.add_argument("--commit")
    parser.add_argument("--agent", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--secure", action="store_true")
    args = parser.parse_args()
    home = args.home.resolve()
    if home.is_relative_to(ROOT):
        raise ValueError("运行数据必须保存在项目目录外")
    data = home / "data"
    if args.action == "doctor":
        print(json.dumps(doctor(home, args.port), indent=2))
        return
    home.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    status = "error"
    try:
        active = current(home)["active"]
        if args.action in {"install", "update", "rollback"}:
            activate(args, home, data)
        elif args.action == "backup":
            with stopped(data):
                print(snapshot(data, active) or "尚未产生运行数据")
        elif not active:
            raise ValueError("尚未安装")
        else:
            folder = home / "versions" / active
            if args.action == "check":
                if not verify(folder, None, data):
                    raise RuntimeError("自检失败")
                print("自检通过", active)
            elif args.action == "diagnose":
                from urllib.request import ProxyHandler, Request, build_opener

                req = Request(f"http://127.0.0.1:{args.port}/api/diagnostic")
                if args.secure:
                    req.add_header("Authorization", "Bearer " + getpass.getpass("访问码 "))
                with build_opener(ProxyHandler({})).open(req, timeout=4) as res:
                    report = json.load(res)
                if report["build"] != active[:10]:
                    raise ValueError("该端口运行的版本与当前选中版本不同")
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                env = os.environ.copy()
                command = [
                    str(python_path(folder)),
                    "-m",
                    "polaris",
                    "--data-dir",
                    str(data),
                    "--port",
                    str(args.port),
                ]
                if args.action == "stop":
                    command.append("--stop")
                elif args.secure:
                    for key, label in (
                        ("POLARIS_ADMIN_TOKEN", "操作员"),
                        ("POLARIS_VIEW_TOKEN", "只读"),
                    ):
                        value = getpass.getpass(label + "访问码（至少 16 位非空白 ASCII 字符） ")
                        if (
                            len(value) < 16
                            or not value.isascii()
                            or any(c.isspace() for c in value)
                        ):
                            raise ValueError("访问码格式不合要求")
                        env[key] = value
                    if secrets.compare_digest(
                        env["POLARIS_ADMIN_TOKEN"], env["POLARIS_VIEW_TOKEN"]
                    ):
                        raise ValueError("访问码不能相同")
                subprocess.run(command, cwd=folder, env=env, check=True)
        status = "completed"
    finally:
        with (home / "operations.jsonl").open("a", encoding="utf-8") as log:
            log.write(
                json.dumps(
                    {
                        "at": dt.datetime.now(dt.UTC).isoformat(),
                        "operator": getpass.getuser(),
                        "action": args.action,
                        "active": current(home)["active"],
                        "status": status,
                        "elapsed_ms": int((time.monotonic() - started) * 1000),
                    }
                )
                + "\n"
            )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print("未完成", error, file=sys.stderr)
        raise SystemExit(1)
