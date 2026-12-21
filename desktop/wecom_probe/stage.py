"""Build an isolated read-only subset of the pinned PyPI wheel. No install hooks."""

import ast
import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
BASE = SOURCE.parents[1]
CACHE = BASE / ".tools/wecom-uia"
OUT = BASE / "build/wecom-probe/runtime"
PYTHON = "python-3.14.4-embed-amd64.zip"
PINS = {
    PYTHON: "cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9",
    "wecom_automation-0.2.1-py3-none-any.whl": "c887df51f9e5b39f1ca6f1d0da3b8e483381c9a6f6d599898b359f12237424d9",
    "uiautomation-2.0.29-py3-none-any.whl": "5dd51c9e77e70470142a13d903be67f256c445e7cf20b47ada0ece2bdaff9f32",
    "comtypes-1.4.16-py3-none-any.whl": "e18d85179ff12955524c5a8c3bc09cb3c0d890f1da4d7123d14244c7b78f84c8",
}
METHODS = [
    "__init__",
    "_safe_attr",
    "_exists",
    "_control",
    "_descendants",
    "_control_text",
    "_normalized_name",
    "get_session_name",
    "_message_root",
    "_message_type",
    "_sender_and_business",
    "_flat_message_content",
    "_flat_message_record",
    "_message_content",
    "_message_values",
    "_message_record",
    "get_chat_msg",
    "_merge_chat_pages",
    "_get_chat_msg_elements",
]


def select(text, names, cls=False):
    tree = ast.parse(text)
    pool = (
        next(n for n in tree.body if getattr(n, "name", None) == "WorkWxHandler").body
        if cls
        else tree.body
    )
    keep = {n.name: n for n in pool if getattr(n, "name", None) in names}
    if set(keep) != set(names):
        raise ValueError("API mismatch")
    lines = text.splitlines(True)
    blocks = []
    for name in names:
        node = keep[name]
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        blocks.append("".join(lines[start - 1 : node.end_lineno]))
    return "\n".join(blocks)


def reader(z):
    dest = OUT / "wecom_automation"
    dest.mkdir(exist_ok=True)
    text = z.read("wecom_automation/_core.py").decode("utf8")
    imports = "import logging,re,time\nfrom collections import Counter\nfrom datetime import datetime\nimport uiautomation as auto\n"
    helpers = select(
        text, ["WorkWechatError", "ElementNotFound", "_parse_dt", "extract_all_text", "ClassName"]
    )
    body = imports + helpers + "\nclass WorkWxHandler:\n" + select(text, METHODS, True)
    for forbidden in (
        "_RemoteProcess",
        "_UIAActivator",
        "_activate",
        "ctypes",
        "SetForegroundWindow",
        "send_message",
        "win32api",
    ):
        if forbidden in body:
            raise ValueError(forbidden)
    # Keep upstream functions byte-for-byte, including their call signatures.
    # Only use_elements=True is permitted. _database is not shipped.
    (dest / "_core.py").write_text(body, "utf8", newline="\n")
    api = select(
        z.read("wecom_automation/api.py").decode("utf8"), ["get_session_name", "get_chat_msg"]
    )
    (dest / "api.py").write_text("_work_wx=None\n" + api, "utf8", newline="\n")
    (dest / "__init__.py").write_text(
        'from .api import get_session_name,get_chat_msg\n__version__="0.2.1"\n', "utf8"
    )
    print("wecom-automation", len(METHODS), "original methods, 2 original API functions")


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for file, digest in PINS.items():
        path = CACHE / file
        name = file.split("-")[0]
        if not path.exists():
            if file == PYTHON:
                url = "https://www.python.org/ftp/python/3.14.4/" + file
            else:
                import json

                with urllib.request.urlopen(
                    "https://pypi.org/pypi/" + name + "/" + file.split("-")[1] + "/json", timeout=15
                ) as r:
                    url = next(x["url"] for x in json.load(r)["urls"] if x["filename"] == file)
            with urllib.request.urlopen(url, timeout=40) as r:
                path.write_bytes(r.read(20000000))
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(file)
        with zipfile.ZipFile(path) as z:
            if file == PYTHON:
                for item in z.namelist():
                    if "/" not in item and not item.endswith((".cat", ".pdb")):
                        z.extract(item, OUT)
                continue
            license_path = next(x for x in z.namelist() if "/LICENSE" in x)
            (OUT / (name + "-LICENSE.txt")).write_bytes(z.read(license_path))
            if name == "wecom_automation":
                reader(z)
            else:
                for item in z.namelist():
                    if (
                        item.startswith(name + "/")
                        and item.endswith((".py", ".dll"))
                        and "/test/" not in item
                    ):
                        z.extract(item, OUT)
    for f in ("verify.py", "read_probe.py"):
        shutil.copyfile(SOURCE / f, OUT / f)


if __name__ == "__main__":
    main()
