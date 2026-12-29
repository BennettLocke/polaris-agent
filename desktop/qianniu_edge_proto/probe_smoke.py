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
                    <table class="next-table buyerSecret order-13912345678">
                    <thead><tr><th><span>商品</span> 信息<th>王小明<th>订单号123456<th>旺旺A937</thead>
                    <tbody><tr class="orderItem-row" data-order-id="123456" data-buyerSecret="buyerSecret" data-row-index="999">
                    <td><div class="product-title">王小明 13912345678 虚构路77号 旺旺A937</div>
                    <span class="qty">×27</span><td><span class="status"><b>等待发货</b></span>
                    <td><i class="order-123456789012">订单号123456789012</i><td>备注请放门口
                    <tr><td>第二行不取<span>已取号</span></table>
                    <div class="next-pagination-total">共 <b>123456</b> 条</div>"""
                        ),
                    ),
                )
                page.goto(VOCAB["paths"][0] + "/123456?buyerSecret#123456")
                page.wait_for_timeout(4800 if case == "frame" else 1800)
                value = (root / "schema_probe.json").read_text(encoding="utf8")
                for secret in (
                    "buyerSecret",
                    "123456",
                    "王小明",
                    "13912345678",
                    "虚构路",
                    "旺旺A937",
                    "请放门口",
                    "×27",
                    "第二行不取",
                ):
                    assert secret not in value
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
                assert data["headers"] == ["商品信息", "<masked>", "<masked>", "<masked>"]
                assert data["badges"] == ["等待发货"]
                assert data["totals"] == ["共#条"]
                assert data["rows"][0] == {
                    "classes": ["orderItem-row"],
                    "data": ["data-order-id", "<masked>", "data-row-index"],
                }
                assert data["rowShape"] == {
                    "count": 4,
                    "columns": [
                        {"classes": ["product-title", "qty"], "badges": [], "quantity": True},
                        {"classes": ["status"], "badges": ["等待发货"], "quantity": False},
                        {"classes": [], "badges": [], "quantity": False},
                        {"classes": [], "badges": [], "quantity": False},
                    ],
                }
                print("Offline probe OK")
            finally:
                browser.close()
                http.shutdown()
                thread.join()


with sync_playwright() as playwright:
    for case in ("table", "gate", "frame"):
        smoke(playwright, case)
        print(case, "OK")
