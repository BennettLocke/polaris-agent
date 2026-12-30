"""Playwright intercepts the entire synthetic order page. No external DNS or browser profile."""

import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from receiver import Handler, day, server
from uplink import project, validate_wire

EXT = Path(__file__).resolve().parent / "extension"
HEADERS = (
    "收件信息 订单号 付款时间 合计 商品规格 数量 交易状态 运单号 打印状态 买家留言 包裹号 最晚发货"
)
HEAD = "<thead><tr>" + "".join(f"<th>{h}</th>" for h in HEADERS.split()) + "</tr></thead>"
PRIVATE = '<td class="private">虚构姓名 13812345678</td>'
SHELL = f"""
<div role="alert" hidden>登录</div><input type="password" hidden>
<div class="next-loading-tip">unrelated</div>
<iframe hidden srcdoc=""></iframe>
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

            def read(timeout=4):
                assert received.wait(timeout), payloads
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

            assert "table/no_rows tablesCount=3 rowsCount=0" in read()
            diag = json.loads(payloads[-1])["diagnostic"]
            assert diag["iframeCount"] == 1 and diag["tableSummaries"][0]["thCount"] == 12
            assert diag["tableSummaries"][2]["tdMaxInRow"] == 1
            today = day(http.started)
            first = order(1, today, "未打印", "武夷岩茶礼盒250g×2罐", grouped=True) + order(
                2, today, "已打印"
            )
            page.evaluate(
                """([rows, pager]) => {
                const timer = setInterval(() => document.body.dataset.tick = Date.now(), 50);
                setTimeout(() => {
                    document.querySelector('#rows').innerHTML = rows;
                    document.querySelector('.next-pagination').innerHTML = pager;
                }, 700);
                setTimeout(() => clearInterval(timer), 3500);
            }""",
                [first, PAGER.format(1)],
            )
            assert "清单不全" in read()
            assert json.loads(payloads[-1])["state"] == "orders"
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
                const bodyBox = root.querySelector('.next-table-body');
                root.after(bodyBox);
                const sibling = read(document);
                root.append(bodyBox);
                const bodyTable = bodyBox.querySelector('table');
                const orderRows = [...bodyTable.rows];
                bodyTable.remove();
                for (const group of [orderRows.slice(0,2),orderRows.slice(2)]) {
                    const sub = document.createElement("table");
                    sub.createTBody().append(...group.map(r => r.cloneNode(true)));
                    bodyBox.append(sub);
                }
                const cards = read(document);
                const div = document.createElement("div");
                div.className = "order-card";
                for (const td of orderRows[2].cells) {
                    const cell = document.createElement("div");
                    cell.className = "order-cell " + td.className;
                    cell.append(...[...td.childNodes].map(n => n.cloneNode(true)));
                    div.append(cell);
                }
                bodyBox.replaceChildren(div);
                const divCard = read(document);
                bodyBox.replaceChildren(bodyTable);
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
                    JSON.stringify(split) === JSON.stringify(sibling) &&
                    JSON.stringify(split) === JSON.stringify(cards) &&
                    divCard.rows.length === 1 && divCard.rows[0].printing === "printed" &&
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
            assert "武夷岩茶礼盒250g×2罐 × 2、蓝色 L × 1" in text and "总包裹数 1" in text
            assert "部分打印" in text and "已取号未打" in text and "规格待核" in text
            render('<tr class="first last no-hover"><td colspan="12">暂无数据</td></tr>')
            assert "加载中" in read()
            assert "空表" in read(8)
            render(first, '<span class="next-pagination-item">1</span>')
            assert "pagination/invalid_pager" in read()
            # Detached tables with no Fusion wrapper, no total and two independent print badges.
            headers = (
                "选择 标签 收件信息 备注 快递信息 合计 商品信息 付款时间 打印状态 重量 订单号 操作"
            )
            markup = (
                "<section><div><table><thead><tr>"
                + "".join(f"<th>{h}</th>" for h in headers.split())
                + f"""</tr></thead></table></div><div><div><table><tbody><tr>
                <td></td>{PRIVATE}{PRIVATE}{PRIVATE}<td>-</td><td>-</td>
                <td><span>示例包装</span><span>示例泡袋-AB12345;50个;80mm×120mm</span>
                <b>商家编码</b><i>internalSKU</i><span>x</span><span>2</span></td>
                <td>-</td><td><span>未打快递单</span><span>已打发货单</span></td>
                <td>-</td><td>1234567890123456789<span>复制</span></td><td></td>
                </tr></tbody></table></div></div><table></table></section>
                <div class="next-pagination"><span class="next-pagination-item next-current">1</span>
                <span class="next-pagination-size-selector">每页显示200</span></div>"""
            )
            page.evaluate("html => document.body.innerHTML=html", markup)
            visible = read()
            assert "示例泡袋-AB12345;50个;80mm×120mm × 2（快递单未打）" in visible
            assert "清单不全" in visible and "已核实总包裹数" not in visible
            assert "internalSKU" not in payloads[-1]
            for sku, expected in (
                ("喜悦 半斤-卡其色", "喜悦 半斤-卡其色"),
                ("纯色泡袋 170mm × 2", "纯色泡袋 170mm × 2"),
                ("礼盒138-1234-5678", None),
                ("坑涧肉桂-SJ00900;100个;55MM×150MM", "坑涧肉桂-SJ00900;100个;55MM×150MM"),
                ("泡袋1234567890123456789", None),
            ):
                page.evaluate(
                    "sku => document.querySelector('tbody tr td:nth-child(7) span:nth-child(2)').firstChild.nodeValue = sku",
                    sku,
                )
                assert f"{expected or '规格待核'} × 2（快递单未打）" in read()
                assert json.loads(payloads[-1])["rows"][0]["sku"] == (
                    "示例包装 " + expected if expected else None
                )
                assert "internalSKU" not in payloads[-1] and "138-1234-5678" not in payloads[-1]
            sku = "坑涧肉桂-SJ00900;100个;55MM×150MM"
            decorated = (
                markup.replace("商品信息", "商品信息<button>设置</button>")
                .replace("示例泡袋-AB12345;50个;80mm×120mm", sku)
                .replace("<span>2</span>", "<span>1</span>")
            )
            page.evaluate("html => document.body.innerHTML=html", decorated)
            visible = read()
            assert f"B001 示例包装 {sku} × 1（快递单未打）" in visible, visible
            msg = json.loads(payloads[-1])
            wire = project(msg, msg.pop("captured_at"))
            validate_wire(wire)
            assert wire["rows"] == [
                {"code": "B001", "sku": "示例包装 " + sku, "qty": 1, "printing": "unprinted"}
            ]
            page.evaluate("""() => {
                document.querySelector('tbody tr td:nth-child(7)').innerHTML =
                  '<div class="goods-item"><span>茶叶泡袋</span><span>金色 55MM×150MM</span>' +
                  '<span>¥28.00</span><span>×2</span></div>' +
                  '<div class="goods-item"><span>双罐礼盒</span><span class="sku">300<b>×</b>195<b>×</b>73</span>' +
                  '<span class="custom-text">不可外传</span><span class="qty">3</span></div>';
                document.querySelector('.next-pagination').innerHTML = '共 35 笔，1 / 2 页';
            }""")
            assert "共 35 笔（未自动翻页）" in read()
            msg = json.loads(payloads[-1])
            assert msg["total"] == 35 and msg["page"] == 1
            assert "不可外传" not in payloads[-1]
            wire = project(msg, msg.pop("captured_at"))
            assert wire["count"] == 1 and wire["state"] == "visible"
            assert [(r["code"], r["sku"], r["qty"]) for r in wire["rows"]] == [
                ("B001", "茶叶泡袋 金色 55MM×150MM", 2),
                ("B001", "双罐礼盒 300×195×73", 3),
            ]
            page.evaluate("""() => {
                const row = document.querySelector("tbody tr");
                const second = row.cloneNode(true);
                second.cells[10].textContent = String(10 ** 9 + 8);
                second.cells[6].firstElementChild.remove();
                row.cells[6].lastElementChild.remove();
                row.after(second);
                document.querySelector('.next-pagination').innerHTML = '共 2 条，1 / 1 页';
            }""")
            assert "共 2 笔" in read()
            msg = json.loads(payloads[-1])
            assert project(msg, msg.pop("captured_at"))["state"] == "complete"
            page.evaluate(
                "document.body.insertAdjacentHTML('beforeend','<div id=nocaptcha>滑块</div>')"
            )
            assert "异常停读 slider" in read()
            page.evaluate("document.body.dataset.block = 'login'")
            page.wait_for_timeout(750)
            assert [json.loads(p).get("alert") for p in payloads].count("slider") == 1
            assert len(payloads) == 16  # Includes loading before the unverified empty row.
            stamps = [json.loads(raw)["captured_at"] for raw in payloads]
            assert stamps == sorted(stamps) and min(stamps) >= http.started * 1000
            for secret in ("虚构", "13812345678", "12345678901234", "987654321", "neverSend"):
                assert secret not in "".join(payloads) + text
        finally:
            browser.close()
            http.shutdown()
            thread.join()
