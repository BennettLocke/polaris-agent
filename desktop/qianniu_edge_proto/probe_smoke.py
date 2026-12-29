"""Intercept a synthetic document before any external DNS or network access."""

import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from probe_receiver import VOCAB, prepare


def smoke(playwright, case):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        extension = root / "schema-extension"
        with prepare(root) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            browser = playwright.chromium.launch_persistent_context(
                root / "profile",
                headless=True,
                channel="chromium",
                args=[
                    f"--disable-extensions-except={extension}",
                    f"--load-extension={extension}",
                    "--disable-background-networking",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            try:
                page = browser.new_page()
                page.route(
                    "**/*",
                    lambda req: req.fulfill(
                        content_type="text/html; charset=utf-8",
                        body="""<main class="main"><div role="alert" data-block="notice">异常 失败 错误</div>
                    <input type=password hidden><iframe sandbox srcdoc="buyerSecret"></iframe></main>"""
                        + (
                            '<div class="nc-container">slider</div>'
                            if case == "gate"
                            else ""
                            if case == "frame"
                            else """
                    <table class="next-table buyerSecret"><thead><tr><th>商品<th>buyerSecret</thead>
                    <tbody><tr data-order-id="123456" data-buyerSecret="buyerSecret"><td>buyerSecret<td>
                    <span class="status">已打印</span></table><span class="total">共 123456 条</span>"""
                        ),
                    ),
                )
                page.goto(VOCAB["paths"][0] + "/123456?buyerSecret#123456")
                page.wait_for_timeout(4800 if case == "frame" else 1800)
                value = (root / "schema_probe.json").read_text(encoding="utf8")
                assert "buyerSecret" not in value and "123456" not in value
                data = json.loads(value)
                assert data["path"] == "/home.htm/qn-order"
                if case == "gate":
                    assert data == {"path": "/home.htm/qn-order", "alert": "slider"}
                    return
                assert "error" not in data and data["frames"][0]["sandbox"]
                assert data["frames"][0]["parent"]["classes"] == ["main"]
                if case == "frame":
                    assert not data["tables"]
                    return
                assert data["headers"] == ["商品", "<masked>"] and data["badges"] == ["已打印"]
                assert data["totals"] == ["共#条"] and data["rows"][0]["data"] == [
                    "data-order-id",
                    "<masked>",
                ]
                print("Offline probe OK")
            finally:
                browser.close()
                http.shutdown()
                thread.join()


with sync_playwright() as playwright:
    for case in ("table", "gate", "frame"):
        smoke(playwright, case)
        print(case, "OK")
