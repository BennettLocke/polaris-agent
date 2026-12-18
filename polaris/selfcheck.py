"""Smoke test in a disposable process, with no live channels or paid calls."""

import json
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from . import __version__
from .store import SCHEMA_VERSION
from .web import create_app


def main():
    for key in ("POLARIS_MIMO_ENABLE", "POLARIS_ADMIN_TOKEN", "POLARIS_VIEW_TOKEN"):
        os.environ.pop(key, None)
    with tempfile.TemporaryDirectory() as tmp:

        def client(path):
            return TestClient(
                create_app(path), base_url="http://127.0.0.1", headers={"X-Polaris": "1"}
            )

        with client(Path(tmp)) as http:
            http.get("/").raise_for_status()
            http.post("/api/demo/order").raise_for_status()
            http.post("/api/demo/order").raise_for_status()
            http.post("/api/tasks/1/approve").raise_for_status()
            http.post("/api/demo/customer").raise_for_status()
            http.post("/api/demo/advance").raise_for_status()
        with client(Path(tmp)) as http:
            diag = http.get("/api/diagnostic").json()
            if diag["tasks"] != 3 or diag["receipts"] != 1 or not diag["scheduler"]:
                raise RuntimeError("模拟收发或重启检查失败")
        if len(sys.argv) > 1:
            with client(Path(sys.argv[1])) as http:
                http.get("/api/diagnostic").raise_for_status()
        print(json.dumps({"offline": True, "version": __version__, "schema": SCHEMA_VERSION}))


if __name__ == "__main__":
    main()
