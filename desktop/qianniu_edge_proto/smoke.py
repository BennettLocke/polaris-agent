"""Optional offline integration test with an isolated headless Chromium profile."""

import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from receiver import Handler, server

extension = Path(__file__).parent.resolve() / "extension"
payloads = []
received = threading.Event()


class Capture(Handler):
    def do_POST(self):
        import io

        raw = self.rfile.read(int(self.headers["Content-Length"]))
        payloads.append(raw.decode())
        self.rfile = io.BytesIO(raw)
        super().do_POST()
        received.set()


with tempfile.TemporaryDirectory() as profile, sync_playwright() as playwright:
    context = playwright.chromium.launch_persistent_context(
        profile,
        headless=True,
        channel="chromium",
        args=[
            f"--disable-extensions-except={extension}",
            f"--load-extension={extension}",
            "--disable-background-networking",
        ],
    )
    try:
        worker = (context.service_workers or [context.wait_for_event("serviceworker")])[0]
        extension_id = worker.url.split("/")[2]
        options = context.new_page()
        options.goto(f"chrome-extension://{extension_id}/options.html")
        page = context.new_page()
        for gate in ("slider", "login", "qr", "captcha", "error"):
            with server(extension_id) as http:
                http.RequestHandlerClass = Capture
                thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{http.server_port}"

                    def summary(base=base, http=http):
                        return context.request.get(
                            base + "/summary", headers={"Authorization": "Bearer " + http.token}
                        )

                    assert context.request.get(base + "/summary").status == 403
                    assert options.evaluate(
                        "config => chrome.runtime.sendMessage(config)",
                        {"port": http.server_port, "token": http.token},
                    )
                    payloads.clear()
                    for i in (1, 2):
                        received.clear()
                        page.goto(f"{base}/fake/page{i}.html")
                        assert received.wait(3)
                        data = summary().json()
                        assert data["状态"] == "清单不全" if i == 1 else data["待打印包裹数"] == 2
                    assert len(payloads) == 2
                    assert all(
                        s not in "".join(payloads)
                        for s in ("假买家甲", "00000000000", "虚构路99号", "隐私备注XYZ")
                    )
                    if gate == "slider":
                        print(summary().text())
                        assert data["分规格件数"] == {"红色 M": 2, "蓝色 L": 1, "白色 S": 3}
                        assert len(data["需人工核对"]) == 4
                        page.evaluate("document.body.dataset.unrelated = '1'")
                        page.wait_for_timeout(350)
                        assert len(payloads) == 2
                    received.clear()
                    page.evaluate("gate => document.body.dataset.block = gate", gate)
                    assert received.wait(3)
                    assert summary().json()["状态"] == "异常停读 " + gate
                    page.evaluate("delete document.body.dataset.block")
                    page.goto(base + "/fake/page1.html")
                    page.wait_for_timeout(400)
                    assert len(payloads) == 3 and json.loads(payloads[-1]) == {"alert": gate}
                    print(gate, "OK")
                finally:
                    http.shutdown()
                    thread.join()
    finally:
        context.close()
