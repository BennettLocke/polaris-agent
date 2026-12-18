"""Launcher for B's existing low-privilege on-demand task."""

import datetime
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
REPO = Path.home() / "polaris-client"
DESKTOP = Path(os.environ["ProgramData"]) / "Polaris-B"


def main():
    if os.environ["USERNAME"].lower() != "polarisops" or Path.home().name.lower() != "polarisops":
        raise SystemExit("Unexpected user")
    drop = BASE / "ops" / "next-session.json"
    if drop.is_file():
        try:
            codes = json.loads(drop.read_text("ascii"))
        finally:
            drop.unlink(missing_ok=True)
        if abs(time.time() - float(codes["issued"])) > 180:
            raise SystemExit("Expired session")
    else:
        codes = {k: secrets.token_urlsafe(36) for k in ("operator", "viewer")}
    if (
        not all(
            isinstance(codes[k], str) and len(codes[k]) >= 32 and codes[k].isascii()
            for k in ("operator", "viewer")
        )
        or codes["operator"] == codes["viewer"]
    ):
        raise SystemExit("Invalid session")
    key = DESKTOP / "desktop.key"
    if not key.exists():
        with key.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(36))
    desktop = key.read_text("ascii").strip()
    if len(desktop) != 48:
        raise SystemExit("Check local desktop credentials")
    env = dict(
        os.environ,
        PYTHONUTF8="1",
        PYTHONNOUSERSITE="1",
        POLARIS_MIMO_ENABLE="0",
        POLARIS_ADMIN_TOKEN=codes["operator"],
        POLARIS_VIEW_TOKEN=codes["viewer"],
        POLARIS_DESKTOP_TOKEN=desktop,
    )
    env.pop("MIMO_API_KEY", None)
    env["PATH"] = str(BASE / "MinGit/cmd") + os.pathsep + env["PATH"]
    supervisor = BASE / "updater" / "bootstrap.py"
    command = (
        [str(BASE / "updater/.venv/Scripts/python.exe"), "-I", "-B", str(supervisor)]
        if supervisor.is_file()
        else [sys.executable, str(REPO / "station.py"), "start"]
    )
    with (BASE / "logs/station.log").open("a", encoding="utf-8") as log:
        print(
            datetime.datetime.now().isoformat(timespec="seconds"),
            "simulation",
            file=log,
            flush=True,
        )
        return subprocess.run(
            command,
            env=env,
            cwd=REPO,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            check=False,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
