"""Standalone, local-only observer. One disposable child per frame."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

if __package__:
    from .safety import Config, FirstReply, Ledger, ReplyPool
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from safety import Config, FirstReply, Ledger, ReplyPool


MUTEX = r"Local\PolarisB_ForegroundInputLock"


def load_config(path: Path) -> Config:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.keys() - {
        "enabled",
        "popup_guard_enabled",
        "dry_run",
        "popup_guard_dry_run",
        "allow_buyers",
        "transfer_target",
        "replies",
    }:
        raise ValueError("invalid configuration")
    if "popup_guard_dry_run" not in data and "dry_run" in data:
        data = {**data, "popup_guard_dry_run": data["dry_run"]}
    config = Config(**data)
    if not config.dry_run and (
        config.enabled or not config.popup_guard_enabled or config.popup_guard_dry_run
    ):
        raise ValueError("stage one requires dry_run=true")
    return config


def frame_mode(config: Config) -> str:
    if not config.popup_guard_enabled:
        return "--frame"
    return "--guard-plan" if config.popup_guard_dry_run else "--guard-hide"


def capture(exe: Path, config: Config) -> dict:
    result = subprocess.run(
        [str(exe.resolve()), frame_mode(config)], capture_output=True, timeout=12, check=True
    )
    return json.loads(result.stdout.decode("utf-8-sig"))


class Observer:
    def __init__(self, ledger: Ledger, emit):
        self.emit = emit
        self.engine = FirstReply(Config(), ledger, self.alert)
        self.layout = "unknown"
        self.any_overlap = False

    def log(self, decision, **fields):
        self.emit(
            dict(
                timestamp=datetime.now(UTC).isoformat(),
                decision=decision,
                dry_run=self.engine.config.popup_guard_dry_run
                if decision == "popup_guard"
                else self.engine.config.dry_run,
                popup_guard_dry_run=self.engine.config.popup_guard_dry_run,
                layout=self.layout,
                wecom_overlap=self.any_overlap,
                **fields,
            )
        )

    def alert(self, event):
        self.log(
            "halted",
            **event,
            feishu={
                "msg_type": "text",
                "content": {"text": "千牛首响观察已急停，请人工检查：" + event["reason"]},
            },
        )

    def tick(self, path, grab):
        engine = self.engine
        if engine.halted:
            return
        self.layout = "unknown"
        self.any_overlap = False
        try:
            config = load_config(path)
            if config.replies != engine.config.replies:
                engine.generator = ReplyPool(config.replies)
            engine.config = config
            if not (config.enabled or config.popup_guard_enabled):
                self.log("disabled")
                return
            frame = grab()
            self.layout = frame["layout"]
            self.any_overlap = self.layout == "overlap" or frame.get("anyOverlap", False)
            if config.popup_guard_enabled:
                for event in frame["popups"]:
                    self.log("popup_guard", **event)
            if frame["reason"]:
                reason = frame["reason"]
                if reason not in ("slider", "security_popup", "offline"):
                    raise ValueError("unknown safety signal")
                engine.observe(reason)
                return
            if frame["mutex"] != MUTEX:
                raise ValueError("unexpected mutex")
            if not config.enabled:
                engine.observe("ok")
                return
            if frame["matched"] != 1 or self.layout != "separate":
                self.log("window_unconfirmed", matched=frame["matched"])
            elif not frame["rows"]:
                self.log("no_unread")
            else:
                for row in frame["rows"]:
                    self.candidate(row)
            engine.observe("ok")
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            sqlite3.Error,
            subprocess.SubprocessError,
        ) as exc:
            self.log("error", kind=type(exc).__name__)
            engine.observe("error")

    def candidate(self, row):
        buyer = row["buyer"]
        if not isinstance(buyer, str):
            raise TypeError("invalid buyer")
        fields = {
            "x": row["x"],
            "y": row["y"],
            "mutex": MUTEX,
            "lock_acquired": False,
            "buyer_hash": hashlib.sha256(buyer.encode()).hexdigest()[:12] if buyer else None,
        }
        engine = self.engine
        if not engine.allowed(buyer):
            self.log("not_allowed" if buyer else "ocr_empty", **fields)
        elif not engine.ledger.reserve(buyer, engine.config.cooldown_seconds):
            self.log("cooldown", **fields)
        else:
            plan = engine.plan(buyer)
            self.log("would_reply", **fields, reply=plan.reply, delay_seconds=plan.delay_seconds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    folder = args.config.resolve().parent
    log = folder / "observation.jsonl"
    print(log, flush=True)
    with log.open("a", encoding="utf-8", buffering=1) as output:

        def emit(event):
            print(json.dumps(event, ensure_ascii=False), file=output)

        observer = Observer(Ledger(folder / "dry_run.sqlite"), emit)
        while True:
            observer.tick(args.config, lambda: capture(args.exe, observer.engine.config))
            if observer.engine.halted:
                return 2
            config = observer.engine.config
            if args.once or not (config.enabled or config.popup_guard_enabled):
                return int(bool(observer.engine.failures))
            time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
