"""Fixed-origin knowledge sync. Only the dedicated relay uses the network."""

import hashlib
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge21 import package, unpack

WORKER = "0.21.1"
URL = "/api/polaris-agent/knowledge"


def summary(event):
    keys = ["g", "id", "case", "variant", "topics", "route", "sku", "topicId"]
    return dict({k: event[k] for k in keys}, version=str(event["revision"]))


def check(data, version):
    if data["cards"] is None:
        if not version or version != data["version"]:
            raise ValueError("missing payload")
        return None
    raw = package(data["cards"])
    if hashlib.sha256(raw).hexdigest() != data["version"]:
        raise ValueError("invalid snapshot")
    return raw


def serve():
    sys.path.insert(0, str(Path.cwd()))
    from https_preview import HOST, STATION, Gateway

    key = Gateway().key
    for line in sys.stdin.buffer:
        reply = {}
        conn = None
        try:
            pkt = json.loads(line)
            if set(pkt) != {"events", "version"} or len(line) > 7800:
                raise ValueError("packet")
            conn = http.client.HTTPSConnection(HOST, timeout=4)
            body = json.dumps(
                dict(station=STATION, worker=WORKER, **pkt), separators=(",", ":")
            ).encode()
            conn.request(
                "POST",
                URL,
                body,
                {"Content-Type": "application/json", "Authorization": "Bearer " + key},
            )
            res = conn.getresponse()
            if res.status != 200:
                raise OSError("sync")
            value = json.loads(res.read(2000000))
            check(value, pkt["version"])
            reply = value
        except (http.client.HTTPException, ValueError, KeyError, TypeError, OSError):
            pass
        finally:
            if conn:
                conn.close()
        print(json.dumps(reply, ensure_ascii=True, separators=(",", ":")), flush=True)


class Sync:
    def __init__(self, folder):
        self.folder = folder
        self.path = folder / "knowledge211-cache.json"
        self.lock = threading.Lock()
        self.pending = []
        self.version = ""
        self.loaded = ""
        self.when = 0
        self.closing = False
        self.proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--sync"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        threading.Thread(target=self.loop, daemon=True).start()

    def queue(self, event):
        if len(self.pending) < 500:
            self.pending.append(summary(event))

    def update(self):
        with self.lock:
            try:
                batch = self.pending[:8]
                packet = {"version": self.loaded, "events": batch}
                self.proc.stdin.write(json.dumps(packet, separators=(",", ":")).encode() + b"\n")
                self.proc.stdin.flush()
                data = json.loads(self.proc.stdout.readline(2000000))
                raw = check(data, self.loaded)
                if raw is not None and (data["version"] != self.version or not self.path.exists()):
                    temp = self.path.with_suffix(".tmp")
                    temp.write_bytes(raw)
                    temp.replace(self.path)
                del self.pending[: len(batch)]
                self.version = data["version"]
                self.when = time.monotonic()
                return True
            except (OSError, KeyError, ValueError, TypeError):
                self.when = 0
                self.loaded = ""
                self.version = ""
                return False

    def loop(self):
        while not self.closing:
            self.update()
            time.sleep(10)

    def current(self):
        return bool(self.version and self.when and time.monotonic() - self.when < 24)

    def close(self):
        self.closing = True
        self.proc.terminate()


def probe():
    folder = Path(os.environ["TEMP"]) / ("kb211-check-" + str(os.getpid()))
    folder.mkdir()
    sync = Sync(folder)
    try:
        for _ in range(80):
            if sync.current():
                break
            time.sleep(0.1)
        cards, version = unpack(sync.path.read_bytes())
        assert sync.current() and sync.version == version
        print(
            json.dumps(
                {"verified": True, "cards": len(cards), "hash": version[:12], "version": WORKER}
            )
        )
    finally:
        sync.close()
        sync.path.unlink(missing_ok=True)
        folder.rmdir()


if __name__ == "__main__":
    if sys.argv[1:] == ["--sync"]:
        serve()
    elif sys.argv[1:] == ["--probe"]:
        probe()
    else:
        raise ValueError("mode")
