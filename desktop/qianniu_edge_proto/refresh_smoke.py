"""Hermetic MV3 reload through the real paired HTTP handler with a fake HTTPS peer."""

import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from receiver import server
from uplink import Relay

EXT = Path(__file__).resolve().parent / "extension"
HEADERS = (
    "收件信息 订单号 付款时间 合计 商品规格 数量 交易状态 运单号 打印状态 买家留言 包裹号 最晚发货"
)
HTML = (
    '<div class="next-table"><table><thead><tr>'
    + "".join(f"<th>{h}</th>" for h in HEADERS.split())
    + '</tr></thead><tbody><tr><td colspan="12">暂无订单</td></tr></tbody></table></div>'
    + '<div class="next-pagination"><span class="next-pagination-total">共 0 条</span></div>'
)


def smoke():
    results = []
    commands = []

    def peer(result, *, refresh):
        assert refresh
        if result:
            results.append(result)
        elif commands:
            return commands.pop()

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch_persistent_context(
            tmp,
            channel="chromium",
            headless=True,
            args=[
                f"--disable-extensions-except={EXT}",
                f"--load-extension={EXT}",
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        worker = (browser.service_workers or [browser.wait_for_event("serviceworker")])[0]
        extension_id = worker.url.split("/")[2]
        with server(extension_id, 18716) as http:
            http.relay = Relay(peer)
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                options = browser.new_page()
                options.goto(f"chrome-extension://{extension_id}/options.html")
                assert options.evaluate(
                    "m => chrome.runtime.sendMessage(m)", {"port": 18716, "token": http.token}
                )
                page = browser.new_page()
                loads = []

                def serve(route):
                    loads.append(1)
                    route.fulfill(body=HTML, content_type="text/html; charset=utf-8")

                page.route("**/*", serve)
                page.goto("https://qn.taobao.com/home.htm/qn-order/unshipped")
                page.wait_for_timeout(1200)
                old = http.batch.session
                assert old and http.batch.state == "empty"
                command = {
                    "refresh_nonce": "a" * 32,
                    "requested_at": int(time.time() * 1000) + 57000,
                }
                commands.append(command)
                for _ in range(120):
                    page.wait_for_timeout(100)
                    if results:
                        break
                assert len(loads) == 2 and len(results) == 1, (len(loads), len(results))
                result = results[0]
                assert result["command"] == command and result["state"] == "stable", result["state"]
                assert result["snapshot"]["count"] == 0
                assert (
                    result["claimed_at"]
                    < result["snapshot"]["captured_at"]
                    <= result["reported_at"]
                )
                assert result["reported_at"] < command["requested_at"]
                assert old != http.batch.session and not http.batch.mixed
                page.evaluate("""() => {
                    Object.defineProperty(document, 'hidden', {value:true});
                    document.dispatchEvent(new Event("visibilitychange"));
                    document.body.setAttribute("data-tick", "1");
                }""")
                page.wait_for_timeout(1200)
                assert not http.batch.hidden and http.relay.latest is None
                print("MV3 refresh OK")
            finally:
                browser.close()
                http.shutdown()
                thread.join()


if __name__ == "__main__":
    smoke()
