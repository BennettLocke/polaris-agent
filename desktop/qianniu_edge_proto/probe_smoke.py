"""Intercept a synthetic document before any external DNS or network access."""

import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from probe_receiver import VOCAB, prepare

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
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
                    body="""
                <table class="next-table buyerSecret"><thead><tr><th>商品<th>buyerSecret</thead>
                <tbody><tr data-order-id="123456" data-buyerSecret="buyerSecret"><td>buyerSecret<td>
                <span class="status">已打印</span></table><span class="total">共 123456 条</span>""",
                ),
            )
            page.goto(VOCAB["paths"][0] + "/123456?buyerSecret#123456")
            page.wait_for_timeout(1800)
            value = (root / "schema_probe.json").read_text(encoding="utf8")
            assert "buyerSecret" not in value and "123456" not in value
            data = json.loads(value)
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
