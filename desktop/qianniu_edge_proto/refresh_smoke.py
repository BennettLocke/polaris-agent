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


BARE = HTML.split("<tbody>")[0] + "<tbody></tbody></table></div>"
ZERO = (
    BARE
    + '<div class="next-table-empty">暂无相关订单</div><div class="next-pagination">共 0 条</div>'
)
SLOW = (
    BARE
    + """<script>
setTimeout(() => {
  document.querySelector("tbody").innerHTML =
    "<tr><td></td><td>12345678</td><td></td><td></td><td>茶盒</td><td>1</td>" +
    "<td>待发货</td><td>未取号</td><td>未打印</td><td></td><td>987654</td><td>2026-01-01</td></tr>";
  document.body.insertAdjacentHTML("beforeend", '<div class="next-pagination">共 1 条' +
    '<span class="next-pagination-item next-current">1</span>' +
    '<span class="next-pagination-size-selector">10条/页</span></div>');
}, 2000);
</script>"""
)


def check_empty_signals(page):
    page.set_content(ZERO)
    page.add_script_tag(path=str(EXT / "fusion.js"))
    assert page.evaluate("""() => {
        const read = fusionReader("fixture");
        const state = () => read(document, false, true).state;
        const pager = document.querySelector(".next-pagination");
        const marker = document.querySelector(".next-table-empty");
        const root = document.querySelector(".next-table");
        for (const unit of ["条", "笔", "单", "项", "个订单"]) {
            pager.innerHTML = '<span class="next-pagination-total">共 0 ' + unit + '</span>';
            if (state() !== "zero" || read(document).state !== "empty") return false;
        }
        for (const el of [marker, pager, pager.firstChild]) {
            el.hidden = true;
            if (state() !== "empty") return false;
            el.hidden = false;
        }
        root.setAttribute("aria-busy", "true");
        if (state() !== "loading") return false;
        root.removeAttribute("aria-busy");
        root.insertAdjacentHTML("beforeend", '<div class="next-loading-indicator">加载</div>');
        if (state() !== "loading") return false;
        root.lastChild.remove();
        pager.innerHTML = "共 10 条";
        if (state() !== "empty") return false;
        pager.innerHTML = "共 0 条";
        marker.remove();
        if (state() !== "empty") return false;
        document.querySelector("tbody").innerHTML = '<tr><td colspan="12">暂无数据</td></tr>';
        return state() === "zero";
    }""")


def smoke(html, expected):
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
                if expected == 0:
                    check_empty_signals(page)
                loads = []

                def serve(route):
                    loads.append(time.monotonic())
                    route.fulfill(
                        body=html if len(loads) > 1 else HTML,
                        content_type="text/html; charset=utf-8",
                    )

                page.route("**/*", serve)
                page.goto("https://qn.taobao.com/home.htm/qn-order/unshipped")
                page.wait_for_timeout(1200)
                old = http.batch.session
                assert old and http.batch.state == "loading"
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
                elapsed = time.monotonic() - loads[-1]
                result = results[0]
                if expected == "empty":
                    assert 6 <= elapsed < 10, elapsed
                    assert result == {"state": "empty", "command": command}
                    print("MV3 empty OK", round(elapsed, 2))
                    return
                assert result["command"] == command and result["state"] == "stable", result["state"]
                assert result["snapshot"]["count"] == expected
                if expected:
                    assert elapsed >= 2 and result["snapshot"]["rows"]
                else:
                    assert elapsed < 5 and result["snapshot"]["rows"] == []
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
                print("MV3 refresh OK", expected, round(elapsed, 2))
            finally:
                browser.close()
                http.shutdown()
                thread.join()


if __name__ == "__main__":
    smoke(ZERO, 0)
    smoke(BARE, "empty")
    smoke(SLOW, 1)
