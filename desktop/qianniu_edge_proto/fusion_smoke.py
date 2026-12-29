"""Playwright intercepts the entire synthetic order page. No external DNS or browser profile."""

import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from receiver import Handler, day, server

EXT = Path(__file__).resolve().parent / "extension"
HEADERS = (
    "收件信息 订单号 付款时间 合计 商品规格 数量 交易状态 运单号 打印状态 买家留言 包裹号 最晚发货"
)
HEAD = "<thead><tr>" + "".join(f"<th>{h}</th>" for h in HEADERS.split()) + "</tr></thead>"
PRIVATE = '<td class="private">虚构姓名 13812345678</td>'
SHELL = f"""
<div role="alert" hidden>登录</div><input type="password" hidden>
<div class="next-loading-tip">unrelated</div>
<table><tbody><tr><td>筛选</td></tr></tbody></table>
<div class="next-table">
<div class="next-table-header"><table>{HEAD}</table></div>
<div class="next-table-body"><table><tbody id="rows"></tbody></table></div>
<div class="next-table-lock-left"><table><tbody><tr><td>固定</td></tr></tbody></table></div>
</div><div class="next-pagination"></div>"""
PAGER = """
<span class="next-pagination-total">共 4 条，共 2 页</span>
<div class="next-pagination-pages"><ul class="next-pagination-list">
<li class="next-pagination-item next-current">{}</li></ul></div>
<div class="next-pagination-size-selector"><span class="next-select">2 条/页</span></div>"""


def order(i, date, printing, spec="红色 M", grouped=False):
    span = 2 if grouped else 1
    return f"""<tr>{PRIVATE}<td rowspan="{span}">12345678901234{i}</td>
    <td>{date} 12:00</td><td>¥100</td><td>{spec}</td><td>2</td>
    <td>待发货</td><td>未取号</td><td>{printing}</td>{PRIVATE}
    <td>987654321{i}</td><td>{date}</td></tr>""" + (
        f"""<tr>{PRIVATE}<td>{date}</td><td>¥50</td><td>蓝色 L</td><td>1</td>
        <td>待发货</td><td>未取号</td><td>未打印</td>{PRIVATE}
        <td>987654321{i}</td><td>{date}</td></tr>"""
        if grouped
        else ""
    )


received = threading.Event()
payloads = []


class Capture(Handler):
    def do_POST(self):
        import io

        raw = self.rfile.read(int(self.headers["Content-Length"]))
        payloads.append(raw.decode())
        self.rfile = io.BytesIO(raw)
        super().do_POST()
        received.set()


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
    with server(extension_id) as http:
        http.RequestHandlerClass = Capture
        thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{http.server_port}/checklist"
            assert browser.request.get(url).status == 403
            options = browser.new_page()
            options.goto(f"chrome-extension://{extension_id}/options.html")
            assert options.evaluate(
                "m => chrome.runtime.sendMessage(m)",
                {"port": http.server_port, "token": http.token},
            )
            page = browser.new_page()
            page.route(
                "**/*", lambda req: req.fulfill(body=SHELL, content_type="text/html; charset=utf-8")
            )
            page.goto("https://qn.taobao.com/home.htm/qn-order/unshipped?secret=neverSend#orders")

            def read():
                assert received.wait(4), payloads
                received.clear()
                return browser.request.get(
                    url, headers={"Authorization": "Bearer " + http.token}
                ).text()

            def render(rows, pager=""):
                page.evaluate(
                    """([rows, pager]) => {
                    document.querySelector('#rows').innerHTML = rows;
                    document.querySelector('.next-pagination').innerHTML = pager;
                }""",
                    [rows, pager],
                )

            assert "table/no_rows tablesCount=4 rowsCount=0" in read()
            render('<tr class="first last no-hover"><td colspan="12">暂无数据</td></tr>')
            assert "空表" in read()
            today = day(http.started)
            first = order(1, today, "未打印", grouped=True) + order(2, today, "已打印")
            render(first, PAGER.format(1))
            assert "清单不全" in read()
            # Exercise the same parser separately in the page world with a tripwire.
            page.add_script_tag(path=str(EXT / "fusion.js"))
            assert page.evaluate("""() => {
                const original = document.createTreeWalker.bind(document);
                let privateReads = 0;
                document.createTreeWalker = (cell, ...args) => {
                    if (cell.closest('.private')) privateReads++;
                    return original(cell, ...args);
                };
                const read = fusionReader();
                const split = read(document);
                const root = document.querySelector('.next-table');
                root.className = 'custom-table';
                const fallback = read(document);
                root.className = 'next-table';
                const clone = root.cloneNode(true);
                root.after(clone);
                const conflict = read(document);
                clone.remove();
                const head = document.querySelector('.next-table-header thead');
                document.querySelector('.next-table-body table').prepend(head);
                const single = read(document);
                const body = document.querySelector('#rows');
                const originalRows = body.innerHTML;
                body.innerHTML = '<tr><td colspan="12"><table><tbody>' +
                    originalRows + '</tbody></table></td></tr>';
                const wrapped = read(document);
                body.innerHTML = '<tr class="no-hover"><td colspan="12">分组</td></tr>';
                const group = read(document);
                body.innerHTML = originalRows;
                return privateReads === 0 && split.rows.length === 3 &&
                    JSON.stringify(split) === JSON.stringify(fallback) &&
                    conflict.diagnostic.reason === 'multiple_tables' &&
                    JSON.stringify(split) === JSON.stringify(single) &&
                    JSON.stringify(single) === JSON.stringify(wrapped) &&
                    group.state === 'incomplete';
            }""")
            render(
                order(3, today, "部分打印", "红色M13812345678") + order(4, today, "已取号未打"),
                PAGER.format(2),
            )
            text = read()
            print(text)
            assert "红色 M × 2、蓝色 L × 1" in text and "总包裹数 1" in text
            assert "部分打印" in text and "已取号未打" in text and "规格待核" in text
            render(first, '<span class="next-pagination-item">1</span>')
            assert "pagination/invalid_pager" in read()
            page.evaluate(
                "document.body.insertAdjacentHTML('beforeend','<div id=nocaptcha>滑块</div>')"
            )
            assert "异常停读 slider" in read()
            page.evaluate("document.querySelector('input').hidden=false")
            page.wait_for_timeout(750)
            assert [json.loads(p).get("alert") for p in payloads].count("slider") == 1
            assert len(payloads) == 6
            for secret in ("虚构", "13812345678", "12345678901234", "987654321", "neverSend"):
                assert secret not in "".join(payloads) + text
        finally:
            browser.close()
            http.shutdown()
            thread.join()
