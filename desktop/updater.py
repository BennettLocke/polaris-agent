"""Small, stable updater outside the A/B version directories. No arbitrary URLs or commands."""

import ctypes
import hashlib
import http.client
import json
import os
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import certifi
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import station
from desktop.release import MAX_BYTES, check_files, check_package, validate_header, version_tuple

FINAL = {"done", "failed", "reverted"}
API = "https://ai.513sjbz.com/api/polaris-agent/"
LOCAL = "http://127.0.0.1:8716/api/diagnostic"


def write_json(path, doc):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf8") as stream:
        json.dump(doc, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def read_json(path):
    return json.loads(path.read_text("utf8"))


def credential(path):
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    raw = path.read_bytes()
    buf = ctypes.create_string_buffer(raw)
    src, dst = Blob(len(raw), ctypes.addressof(buf)), Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)
    ):
        raise OSError("Cannot load station credential")
    try:
        text = ctypes.string_at(dst.data, dst.size).decode("ascii")
        if not re.fullmatch("[A-Za-z0-9_-]{48}", text):
            raise ValueError("Bad credential")
        return text
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


class DirectOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None


class Channel:
    def __init__(self, base, sid):
        self.key = base / "station/data/device.dpapi"
        self.station = sid
        self.http = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            DirectOnly(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
        )

    def request(self, route, payload):
        if route not in ("updates", "package"):
            raise ValueError("route")
        req = urllib.request.Request(
            API + route,
            data=json.dumps(dict(payload, station=self.station)).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + credential(self.key),
            },
        )
        limit = MAX_BYTES if route == "package" else 16384
        with self.http.open(req, timeout=12 if route == "package" else 4) as resp:
            body = resp.read(limit + 1)
        if len(body) > limit:
            raise ValueError("too large")
        if route == "package":
            return body
        response = json.loads(body)
        if payload["phase"] == "verified" and response.get("approved") != payload["job"]:
            raise ValueError("job no longer approved")
        return response["command"]


def dependencies(lock):
    obj = tomllib.loads(lock.decode("utf8"))
    for package in obj["package"]:
        if package["name"] == "polaris-client":
            package.pop("version", None)
    return obj


class Supervisor:
    def __init__(self, base, sid, public, channel):
        self.base = base
        self.home = base / "station"
        self.data = self.home / "data"
        self.versions = self.home / "versions"
        self.journal = self.home / "update-state.json"
        self.cache = base / "updater/cache"
        self.sid = sid
        self.public = public
        self.channel = channel
        self.record = {"job": "", "phase": "idle", "reason": ""}
        self.child = None
        self.reason = "unknown"

    def phase(self, phase, reason="", notify=True):
        self.record.update(phase=phase, reason=reason, stamp=int(time.time()))
        write_json(self.journal, self.record)
        with (self.home / "deployment.jsonl").open("a", encoding="utf8") as log:
            print(json.dumps(self.record), file=log)
        if notify:
            try:
                self.report()
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                pass

    def report(self):
        selection = station.current(self.home)
        body = {k: self.record[k] for k in ("job", "phase", "reason")}
        return self.channel.request(
            "updates", dict(body, active=selection["active"], previous=selection["previous"] or "")
        )

    def recover(self):
        if not self.journal.exists():
            return
        self.record = read_json(self.journal)
        if self.record["phase"] not in FINAL | {"idle"}:
            with station.stopped(self.data):
                write_json(self.home / "active.json", self.record["before"])
                self.phase("reverted", "interrupted", False)

    def launch(self):
        sha = station.current(self.home)["active"]
        folder = self.versions / sha
        if (folder / "RELEASE").read_text("ascii").strip() != sha:
            raise ValueError("release id")
        # Dependencies come from the provisioned offline runtime, never from the server.
        self.child = subprocess.Popen(
            [
                str(station.python_path(folder)),
                "-B",
                "-m",
                "polaris",
                "--data-dir",
                str(self.data),
                "--port",
                "8716",
            ],
            cwd=folder,
            stdin=subprocess.DEVNULL,
        )

    def stop(self):
        if self.child and self.child.poll() is None:
            (self.data / "stop.request").touch()
            self.child.wait(timeout=20)

    def health(self, sha, version=None, snap=None):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), DirectOnly())
        req = urllib.request.Request(
            LOCAL, headers={"Authorization": "Bearer " + os.environ["POLARIS_VIEW_TOKEN"]}
        )
        before = read_json(snap.with_suffix(".json")) if snap else None
        start = time.monotonic()
        first = None
        while time.monotonic() - start < 35:
            if self.child.poll() is not None:
                raise RuntimeError("service exited")
            try:
                with opener.open(req, timeout=2) as r:
                    d = json.loads(r.read(65536))
                if (
                    d["station"] != self.sid
                    or d["build"] != sha[:10]
                    or d["schema"] != 2
                    or not d["scheduler"]
                ):
                    raise ValueError("unexpected runtime")
                if version and d["version"] != version:
                    raise ValueError("unexpected version")
                if before and (
                    d["receipts"] < before["receipts"] or d["tasks"] < before["visible_tasks"]
                ):
                    raise ValueError("row count mismatch")
                if (
                    first is not None
                    and first < d["heartbeat"]
                    and abs(time.time() - d["heartbeat"]) < 10
                ):
                    return
                if first is None:
                    first = d["heartbeat"]
            except (OSError, TimeoutError):
                pass
            time.sleep(0.45)
        raise RuntimeError("health timeout")

    def check_current(self, sha):
        folder = self.versions / sha
        meta = read_json(self.cache / (sha + ".json"))
        if meta["build"] != sha:
            raise ValueError("release id")
        files = check_package(self.public, meta, (self.cache / (sha + ".zip")).read_bytes())
        check_files(folder, files)
        return meta

    def prepare(self, cmd):
        self.reason = "signature"
        meta = cmd["manifest"]
        validate_header(self.public, meta)
        target = meta["build"]
        before = self.record["before"]
        original = self.check_current(before["active"])
        self.reason = "state"
        if cmd["origin"] != before["active"] or target == before["active"]:
            raise ValueError("wrong origin")
        if cmd["action"] == "rollback":
            if target != before["previous"] or version_tuple(meta["version"]) >= version_tuple(
                original["version"]
            ):
                raise ValueError("not the last version")
        elif cmd["action"] != "update" or version_tuple(meta["version"]) <= version_tuple(
            original["version"]
        ):
            raise ValueError("not a newer release")
        self.reason = "network"
        raw = self.channel.request("package", {"job": cmd["job"]})
        self.reason = "integrity"
        files = check_package(self.public, meta, raw)
        self.reason = "environment"
        lock = (self.base / "updater/uv.lock").read_bytes()
        if (
            dependencies(lock) != dependencies(files["uv.lock"])
            or shutil.disk_usage(self.home).free < 600 * 1024 * 1024
        ):
            raise ValueError("offline environment not compatible")
        if tomllib.loads(files["pyproject.toml"].decode())["project"]["version"] != meta["version"]:
            raise ValueError("version")
        dest = self.versions / target
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=self.versions, prefix="prepare-") as tmp:
                stage = Path(tmp) / "runtime"
                for name, content in files.items():
                    path = stage / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
                (stage / "RELEASE").write_text(target, encoding="ascii")
                subprocess.run(
                    [
                        sys._base_executable,
                        "-I",
                        "-m",
                        "venv",
                        "--without-pip",
                        str(stage / ".venv"),
                    ],
                    check=True,
                    timeout=45,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                )
                shutil.copytree(
                    self.base / "updater/site-packages",
                    stage / ".venv/Lib/site-packages",
                    dirs_exist_ok=True,
                )
                stage.rename(dest)
        self.reason = "integrity"
        check_files(dest, files)
        if (dest / "RELEASE").read_text("ascii").strip() != target:
            raise ValueError("release")
        tmp = self.cache / (target + ".tmpzip")
        tmp.write_bytes(raw)
        tmp.replace(self.cache / (target + ".zip"))
        write_json(self.cache / (target + ".json"), meta)
        self.reason = "preflight"
        if not station.verify(dest, None, self.data):
            raise RuntimeError("selfcheck")

    def preflight(self, snap, cmd):
        info = read_json(snap.with_suffix(".json"))
        if info["schema"] != 2 or info["sha256"] != hashlib.sha256(snap.read_bytes()).hexdigest():
            raise ValueError("backup")
        import contextlib

        with contextlib.closing(sqlite3.connect(snap.as_uri() + "?mode=ro", uri=True)) as db:
            info["visible_tasks"] = db.execute(
                "SELECT count(*) FROM tasks WHERE status!='archived'"
            ).fetchone()[0]
            info["pending"] = db.execute("SELECT count(*) FROM pending").fetchone()[0]
            info["review"] = db.execute(
                "SELECT count(*) FROM tasks WHERE status='review'"
            ).fetchone()[0]
        write_json(snap.with_suffix(".json"), info)
        self.reason = "preflight"
        target = cmd["manifest"]["build"]
        if not station.verify(self.versions / target, snap, self.data):
            raise RuntimeError("data selfcheck")

    def execute(self, cmd):
        if not isinstance(cmd, dict) or not re.fullmatch("[a-f0-9]{32}", str(cmd.get("job", ""))):
            return
        if cmd["job"] == self.record["job"]:
            return
        before = station.current(self.home)
        self.record = {
            "job": cmd["job"],
            "before": before,
            "target": cmd["manifest"].get("build", ""),
        }
        self.phase("download", notify=False)
        swapped = False
        stopped = False
        self.reason = "integrity"
        try:
            self.prepare(cmd)
            self.phase("verified", notify=False)
            self.reason = "authorization"
            self.report()
            target = cmd["manifest"]["build"]
            self.reason = "busy"
            if station.current(self.home) != before:
                raise ValueError("version changed")
            self.stop()
            stopped = True
            self.reason = "backup"
            self.phase("backup", notify=False)
            with station.stopped(self.data):
                if station.current(self.home) != before:
                    raise ValueError("version changed")
                snap = station.snapshot(self.data, before["active"])
                self.record["snapshot"] = snap.name
                self.preflight(snap, cmd)
                self.phase("switching", notify=False)
                station.switch(self.home, target, lambda: True)
                swapped = True
            self.reason = "health"
            self.launch()
            self.phase("checking")
            self.health(target, cmd["manifest"]["version"], snap)
        except Exception as err:  # noqa: BLE001 - restore the last working build on any failure
            print("Update blocked", self.reason, type(err).__name__, flush=True)
            if stopped:
                if swapped:
                    self.stop()
                    with station.stopped(self.data):
                        write_json(self.home / "active.json", before)
                self.launch()
                self.health(before["active"])
            self.phase("reverted" if swapped else "failed", self.reason)
            return
        self.phase("done")

    def loop(self):
        self.recover()
        self.launch()
        self.health(station.current(self.home)["active"])
        while self.child.poll() is None:
            try:
                command = self.report()
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                command = None
            if command and self.child.poll() is None:
                self.execute(command)
            try:
                return self.child.wait(timeout=7)
            except subprocess.TimeoutExpired:
                pass
        return self.child.returncode


def main(base):
    config = read_json(base / "updater/station.json")
    sid = config["station"]
    public = Ed25519PublicKey.from_public_bytes((base / "updater/publisher.pub").read_bytes())
    return Supervisor(base, sid, public, Channel(base, sid)).loop()
