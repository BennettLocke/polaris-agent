"""Build a dedicated one-shot unpacked extension and receive one vocabulary-only schema."""

import argparse
import base64
import hashlib
import json
import re
import secrets
import shutil
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import receiver
else:
    import receiver

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "probe"
VOCAB = json.loads((SOURCE / "vocab.json").read_text(encoding="utf8"))
PUBLIC = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAoEoSTn9+CK9oTd8Pra+CX7Pv4PHDcT/Eocu5HJti+gHpxiGClxb99/L519foAp64ixZIQ3pWeKu+ZUruoCQ+JqONxozpr/bIVbI5DFQimTDIseBqimyMEi2NtYmx1CVGAOCFYj1QrzsFT+v3gZ8bGRbKd+G4tffOehyTBeAeDeeLvT734To3OqYfsse9f+VYZvvPnPOlTvY9Zjn7fZ0PVzxYRmQpmu2SGZAcHTQLqvpPIiS7JeEFhz/QG7ciseTtljCcVtrJHP0detzdksWsQF03TDyAKhkrGBJRDewK+d45C5n5HCPBr10cIzRFARtZ5tOpOKIB0InsEAywEm8hcwIDAQAB"
EXT_ID = "".join(
    chr(97 + int(n, 16)) for n in hashlib.sha256(base64.b64decode(PUBLIC)).hexdigest()[:32]
)
check = receiver.check


def structural(value, data):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z_-][a-zA-Z0-9_-]{1,60}", value):
        return False
    if re.search(r"[0-9]{5}|[a-fA-F0-9]{12}", value) or (data and not value.startswith("data-")):
        return False
    name = value[5:] if data else value
    words = re.sub(r"([a-z])([A-Z])", r"\1-\2", name).lower().strip("-_")
    return bool(words) and all(word in VOCAB["uiWords"] for word in re.split("[-_]+", words))


def validate_schema(msg):
    check(type(msg) is dict)
    check(msg.get("path") in [urlsplit(path).path for path in VOCAB["paths"]])
    if "alert" in msg:
        check(set(msg) == {"path", "alert"} and msg["alert"] in receiver.ALERTS)
        return
    if "error" in msg:
        error = msg["error"]
        check(type(error) is dict and set(error) == {"name", "file", "line"})
        check(
            error["name"]
            in (
                "TypeError",
                "ReferenceError",
                "RangeError",
                "SyntaxError",
                "SecurityError",
                "Error",
            )
        )
        check(error["file"] in ("schema", "watch", "unknown"))
        check(type(error["line"]) is int and 0 <= error["line"] <= 9999)
        if set(msg) == {"path", "error"}:
            return
    check(
        set(msg) - {"error"}
        == {
            "path",
            "containers",
            "frames",
            "tables",
            "rows",
            "rowShape",
            "pagination",
            "headers",
            "totals",
            "badges",
        }
    )

    def bounded(items):
        check(type(items) is list and len(items) <= 12)
        return items

    def values(items, key):
        for item in bounded(items):
            check(item == "<masked>" or item in VOCAB[key])

    def names(items, data=False):
        check(type(items) is list and len(items) <= 4)
        for item in items:
            check(item == "<masked>" or structural(item, data))

    shape = msg["rowShape"]
    if shape is not None:
        check(type(shape) is dict and set(shape) == {"count", "columns"})
        check(type(shape["count"]) is int and 1 <= shape["count"] <= 64)
        check(type(shape["columns"]) is list and len(shape["columns"]) == shape["count"])
        for column in shape["columns"]:
            check(type(column) is dict and set(column) == {"classes", "badges", "quantity"})
            names(column["classes"])
            check(type(column["quantity"]) is bool)
            for badge in bounded(column["badges"]):
                check(badge in VOCAB["badges"])
            check(len(column["badges"]) <= 8)

    def element(el):
        check(type(el) is dict and set(el) == {"classes", "data"})
        names(el["classes"])
        names(el["data"], True)

    for group in ("containers", "tables", "rows", "pagination"):
        for el in bounded(msg[group]):
            element(el)
    for frame in bounded(msg["frames"]):
        check(
            type(frame) is dict and set(frame) == {"classes", "data", "parent", "srcdoc", "sandbox"}
        )
        element({k: frame[k] for k in ("classes", "data")})
        if frame["parent"] is not None:
            element(frame["parent"])
        check(type(frame["srcdoc"]) is bool and type(frame["sandbox"]) is bool)
    for label in bounded(msg["headers"]):
        check(isinstance(label, str) and len(label) <= 16 and not re.search(r"[0-9]{5}", label))
        check(
            label == "<masked>"
            or all(part in VOCAB["headers"] for part in re.split("[、|／/·]", label))
        )
    values(msg["totals"], "pagers")
    values(msg["badges"], "badges")


class Probe(receiver.Handler):
    def do_GET(self):
        self.respond(404)


class Capture:
    def __init__(self, path):
        self.path = path
        self.done = False

    def accept(self, msg, now):
        if self.done:
            return False
        validate_schema(msg)
        with self.path.open("x", encoding="utf8") as out:
            json.dump(msg, out, ensure_ascii=False, indent=2)
        self.done = True
        return True


def stage(root):
    extension = root / "schema-extension"
    extension.mkdir(exist_ok=True)
    manifest = {
        "name": "千牛 · 一次性脱敏结构诊断",
        "manifest_version": 3,
        "version": "0.3.0",
        "key": PUBLIC,
        "permissions": ["storage"],
        "host_permissions": ["http://127.0.0.1/*"],
        "background": {"service_worker": "worker.js"},
        "content_scripts": [
            {
                "world": "ISOLATED",
                "matches": [p + "*" for p in VOCAB["paths"]],
                "js": ["vocab.js", "schema.js", "watch.js"],
            }
        ],
    }
    for name in ("worker.js", "watch.js", "schema.js"):
        shutil.copyfile(SOURCE / name, extension / name)
    (extension / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    (extension / "vocab.js").write_text("const vocab = " + json.dumps(VOCAB) + ";", encoding="utf8")
    return extension


def prepare(root):
    path = root / "schema_probe.json"
    if path.exists():
        raise FileExistsError("Archive previous schema_probe.json before a new run")
    extension = stage(root)
    http = receiver.server(EXT_ID)
    http.RequestHandlerClass = Probe
    http.batch = Capture(path)
    config = extension / "config.js"
    config.write_text(
        f'const port={http.server_port}, pairing="{http.token}", run="{secrets.token_hex(16)}";',
        encoding="utf8",
    )
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stage", action="store_true", help="Build files only. Start before loading."
    )
    args = parser.parse_args()
    if args.stage:
        stage(ROOT)
        print("Prepared static files only. Start receiver before loading.")
        raise SystemExit(0)
    with prepare(ROOT) as http:
        print("Waiting for one schema in", ROOT, flush=True)
        http.timeout = 1
        while not http.batch.done:
            http.handle_request()
