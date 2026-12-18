"""Provision the control tables on a new installation."""

import json
import os
import sys
from pathlib import Path

import console
from dotenv import dotenv_values

base = Path(__file__).resolve().parent
folder = base / "private"
folder.mkdir(exist_ok=True, mode=0o700)
os.environ["CREDENTIALS_DIRECTORY"] = str(folder)
config = dotenv_values("/opt/sjagent/.env")


def value(k):
    return config.get("SJAGENT_CORE_DB_" + k)


assert value("NAME") == "sjagent_core"
database = {
    "host": value("HOST") or "127.0.0.1",
    "port": int(value("PORT") or 3306),
    "user": value("USER"),
    "password": value("PASSWORD"),
    "database": value("NAME"),
}
os.umask(0o077)
with (folder / "database").open("x", encoding="utf8") as f:
    json.dump(database, f)
with console.transaction() as q:
    existing = q(
        "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name LIKE 'polaris%%'"
    ).fetchall()
    if existing:
        sys.exit("Unexpected existing tables")
    for statement in console.SCHEMA + console.updates.SCHEMA:
        q(statement + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
    print("Control tables ready", len(console.SCHEMA + console.updates.SCHEMA))
