"""Build a dedicated one-shot unpacked extension and receive one vocabulary-only schema."""

import argparse
import base64
import hashlib
import json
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


def validate_schema(msg):
    check(type(msg) is dict)
    check(set(msg) == {"path", "tables", "rows", "pagination", "headers", "totals", "badges"})
    check(msg["path"] in [urlsplit(path).path for path in VOCAB["paths"]])

    def values(items, key):
        check(type(items) is list and len(items) <= 12)
        for item in items:
            check(item == "<masked>" or item in VOCAB[key])

    for group in ("tables", "rows", "pagination"):
        check(type(msg[group]) is list and len(msg[group]) <= 12)
        for el in msg[group]:
            check(type(el) is dict and set(el) == {"classes", "data"})
            for key in el:
                values(el[key], key)
    values(msg["headers"], "headers")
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
        if msg != {"alert": "error"}:
            validate_schema(msg)
        with self.path.open("x", encoding="utf8") as out:
            json.dump(msg, out, ensure_ascii=False, indent=2)
        self.done = True
        return True


def prepare(root):
    path = root / "schema_probe.json"
    if path.exists():
        raise FileExistsError("Archive previous schema_probe.json before a new run")
    extension = root / "schema-extension"
    extension.mkdir(exist_ok=True)
    manifest = {
        "name": "千牛 · 一次性脱敏结构诊断",
        "manifest_version": 3,
        "version": "0.1.0",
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
    with prepare(ROOT) as http:
        if args.stage:
            print("Prepared schema-extension without starting a listener")
            raise SystemExit(0)
        print("Waiting for one schema in", ROOT, flush=True)
        http.timeout = 1
        while not http.batch.done:
            http.handle_request()
