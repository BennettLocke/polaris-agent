"""Offline browser regression against a compiled admin_dist directory.

Run python website/browser_smoke.py PATH_TO_ADMIN_DIST. No request goes to a live site.
Uses Flask's temporary SQLite database and synthetic admin/staff accounts.
"""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

q = Path(sys.argv[1]).resolve()
if not (q / "index.html").is_file():
    raise ValueError("Pass a built admin_dist directory")
from unittest.mock import patch

import console
import knowledge

site = "https://ai.513sjbz.com"


def check(browser, width, admin):
    p = browser.new_page(viewport={"width": width, "height": 920})
    errs = []
    tmp = tempfile.TemporaryDirectory()
    here = Path(tmp.name)
    c = console.create_app(
        str(Path(tmp.name) / "qa.sqlite"), lambda x: 9 if admin and x == "admin" else None
    ).test_client()
    c.set_cookie("session", "admin")
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    writes = []
    user = {
        "id": 23,
        "native_user_id": 23,
        "role": "admin" if admin else "staff",
        "is_admin": int(admin),
        "display_name": "测试",
        "username": "QA",
        "permissions": ["设置", "开单"] if admin else ["开单"],
    }
    d = {
        "station": "ec2b1005",
        "revision": 1,
        "applied": 1,
        "minutes": 5,
        "paused": 0,
        "seen": 1797594240,
        "applied_at": 1797594240,
        "local_pause": 0,
        "version": "0.4.0",
        "desktop": "online",
        "waiting": 0,
        "previews": 0,
        "error": "",
        "revoked": 0,
    }

    m=console.purchase.parallel
    fake=dict(m.example(),id=123,ts=console.now(),origin="开单补货",doc="IN11111111111111111",vendor=5)
    def intercept(route):
        req = route.request
        path = req.url.removeprefix(site).split("?")[0].split("#")[0]
        if path.startswith("/admin"):
            file = q / (
                "assets/" + Path(path).name if path.startswith("/admin/assets") else "index.html"
            )
            return route.fulfill(
                path=str(file),
                content_type="application/javascript"
                if file.suffix == ".js"
                else "text/css"
                if file.suffix == ".css"
                else "text/html;charset=utf-8",
            )
        if path in ("/api/polaris/knowledge", "/api/polaris/purchase"):
            if not admin:
                errs.append("staff requested admin API")

            def ai_mock(q):
                return {"provider": "MiMo", "topic": "bag", "answer": "请问您想选哪款泡袋呢？"}

            with patch.object(knowledge, "organize", side_effect=ai_mock), patch.object(console.purchase, "suppliers", return_value={5:"测试厂家"}),patch.object(m,"watermark",return_value=100),patch.object(m,"read",return_value=[fake]):
                resp = c.open(
                    path,
                    method=req.method,
                    headers={
                        "Origin": site,
                        "X-Polaris-Admin": req.headers.get("x-polaris-admin", ""),
                    },
                    json=req.post_data_json,
                )
            if resp.status_code != 200:
                print("KB error", resp.status_code, resp.data[:110])
            return route.fulfill(status=resp.status_code, json=resp.get_json())
        if req.method != "GET":
            writes.append(path)
        if path == "/api/web-auth/me":
            return route.fulfill(json={"data": {"user": user}, "code": 0})
        if path == "/api/polaris/overview":
            if not admin:
                errs.append("staff requested admin API")
            return route.fulfill(
                json={
                    "devices": [d],
                    "history": [
                        {
                            "station": d["station"],
                            "actor": 0,
                            "revision": 1,
                            "minutes": 5,
                            "paused": 0,
                            "stamp": d["seen"],
                        }
                    ],
                    "now": 1797594255,
                }
            )
        if path == "/api/polaris/releases":
            new = d["version"] == "0.5.0"
            return route.fulfill(
                json={
                    "stations": [
                        {
                            "station": d["station"],
                            "active": ("b" if new else "a") * 40,
                            "previous": ("a" if new else "b") * 40,
                            "seen": d["seen"],
                            "busy": "",
                        }
                    ],
                    "releases": [
                        {"build": x * 40, "version": v} for x, v in [("a", "0.4.0"), ("b", "0.5.0")]
                    ],
                    "history": [],
                    "now": 1797594255,
                }
            )
        if path == "/api/polaris/deploy":
            b = req.post_data_json
            assert b["station"] == d["station"] and b["active"] != b["target"]
            assert b["target"] == ("b" if b["action"] == "update" else "a") * 40
            d["version"] = "0.5.0" if b["action"] == "update" else "0.4.0"
            return route.fulfill(json={"job": "test"})
        if path == "/api/polaris/codes":
            return route.fulfill(json={"code": "ABCD123456789ABC"})
        if path == "/api/polaris/rules":
            b = req.post_data_json
            assert b["base_revision"] == d["revision"]
            d.update(minutes=b["minutes"], paused=int(b["paused"]), revision=d["revision"] + 1)
            return route.fulfill(json={"revision": d["revision"]})
        return route.fulfill(json={"code": 0, "data": {"list": [], "total": 0, "items": []}})

    p.route("**/*", intercept)
    p.on("dialog", lambda m: m.accept())
    p.goto(site + "/admin/polaris")
    p.wait_for_timeout(850)
    print(width, admin, p.url, errs)
    p.screenshot(path=here / f"qa-{width}-{admin}.png", full_page=True)
    if admin:
        p.set_default_timeout(3500)
        p.locator(".pk-navigation").get_by_text("设备与规则",exact=True).click()
        p.locator(".pl-management>summary").click()
        p.locator(".pl-card").first.wait_for()
        assert not errs
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        p.get_by_text("在线更新", exact=True).click()
        p.get_by_text("回退到 v0.4.0", exact=True).click()
        p.get_by_text("在线更新", exact=True).wait_for()
        assert writes == ["/api/polaris/deploy"] * 2
        writes.clear()
        p.get_by_label("等待分钟").fill("3")
        p.get_by_text("发布规则", exact=True).click()
        p.get_by_text("第 2 版 · 允许", exact=True).wait_for()
        assert (
            p.get_by_label("等待分钟").input_value() == "3"
            and not p.get_by_text("载入最新版").count()
        ), "stale draft after publish"
        p.get_by_text("网站暂停", exact=True).click()
        p.get_by_text("解除网站暂停").wait_for()
        p.get_by_text("配对设备", exact=True).click()
        p.get_by_text("ABCD123456789ABC").wait_for()
        p.get_by_label("等待分钟").fill("8")
        d.update(minutes=6, revision=4)
        p.locator(".pl-main").get_by_text("刷新", exact=True).click()
        p.get_by_text("载入最新版").wait_for()
        assert p.get_by_label("等待分钟").input_value() == "8"
        assert not p.get_by_text("发布规则", exact=True).is_enabled()
        p.get_by_text("载入最新版").click()
        assert p.get_by_label("等待分钟").input_value() == "6"
        assert writes == ["/api/polaris/rules", "/api/polaris/rules", "/api/polaris/codes"], writes
    else:
        assert (
            not p.locator(".pl-main").count()
            and not p.get_by_text("桌面智能体").count()
            and "staff requested admin API" not in errs
        )
    if admin:
        p.get_by_text("知识库", exact=True).click()
        p.locator(".pk-list button").first.wait_for()
        assert p.url.endswith("#knowledge")
        p.screenshot(path=here / f"kb-{width}.png", full_page=True)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

        def click(t):
            p.locator(".pkb").get_by_role("button", name=t, exact=True).click()

        click("AI 整理追问")
        p.get_by_text("MiMo 已生成草稿", exact=False).wait_for()
        assert p.get_by_label("标准回复").input_value() == "请问您想选哪款泡袋呢？"
        p.get_by_label("标准回复").fill("请问您需要哪种茶叶的包装呢？")
        click("保存草稿")
        click("审核发布")
        p.get_by_text("审核发布完成。", exact=False).wait_for()
        click("撤回线上版")
        p.get_by_text("撤回完成。", exact=False).wait_for()
        click("版本记录")
        p.get_by_text("恢复为草稿", exact=True).first.click()
        p.get_by_text("恢复草稿完成。", exact=False).wait_for()
        click("试问")
        p.get_by_label("试问内容").fill("SJ1111 还有300套吗")
        click("检查匹配")
        p.get_by_text("查询实时库存", exact=False).wait_for()
        click("问题归类")
        p.locator(".pk-empty").wait_for()
        p.locator("input[type=file]").set_input_files(
            {
                "name": "demo.csv",
                "mimeType": "text/csv",
                "buffer": "问题,回答\n小泡袋,样例一\n大泡袋,样例二".encode(),
            }
        )
        p.get_by_text("待导入 2 条").wait_for()
        p.locator(".pkb article .pk-primary").first.click()
        p.locator(".pk-import").wait_for(state="detached")
        p.reload()
        p.locator(".pk-list button").first.wait_for()
        assert p.locator(".pk-list button").count() == 9
        p.locator(".pk-navigation").get_by_text("设备与规则", exact=True).click()
        p.locator(".pl-management>summary").wait_for()
        p.get_by_text("消息队列", exact=True).click()
        def press(name):
            p.get_by_role("button",name=name,exact=True).click(timeout=5000)
        def fits(name):
            assert p.evaluate("document.documentElement.scrollWidth")<=width+1,name
        def saved(text):
            p.locator(".ops31 [role=status]",has_text=text).wait_for(timeout=6000)
        p.locator(".o-meta").get_by_text("今日通知",exact=False).wait_for(timeout=5500)
        assert p.locator(".ops31 nav").count()==0 and p.locator(".pk-navigation button").count()==4
        for name in ["群管理","进货对照","手动测试","测试日报","群权限","新建通知"]:
            assert not p.locator(".ops31").get_by_text(name, exact=True).count()
        p.get_by_label("更多管理").select_option("5")
        press("昨天")
        p.get_by_text("暂无昨日对账").wait_for(timeout=5000)
        press("今天")
        p.get_by_text("工位与扫描详情",exact=False).first.click(timeout=4000)
        press("查看趋势与厂家记录")
        p.get_by_text("厂家发送记录",exact=True).wait_for(timeout=3000)
        fits("records")
        press("收起统计")
        p.get_by_label("更多管理").select_option("1")
        press("通用模板")
        sample="商品：刻度半斤\n颜色：红色\n进货：3件\n备注：送至百鑫"
        preview=p.locator("pre").filter(has_text="商品：刻度半斤")
        assert preview.inner_text()==sample
        p.get_by_label("进货备注").fill("加急")
        assert preview.inner_text()==sample+"，加急"
        press("保存设置")
        saved("通用模板已更新")
        press("测试厂家绑定")
        p.get_by_label("企业微信群全名").fill("星光厂家群")
        fits("edit")
        press("保存并自动启用")
        saved("B 会自动核实")
        p.get_by_text("等待 B 核实",exact=True).wait_for(timeout=6000)
        p.get_by_placeholder("搜索厂家或进货群").fill("星光")
        p.get_by_label("绑定状态").select_option("待核实")
        press("测试厂家编辑")
        p.get_by_label("自动发送新进货通知").uncheck()
        press("保存设置")
        saved("厂家设置已保存")
        fits("suppliers")
        p.get_by_label("更多管理").select_option("2")
        p.get_by_label("通知模板").select_option("商品优先")
        p.get_by_label("每天 09:00",exact=False).uncheck()
        press("保存内部通知")
        saved("已保存内部通知")
        fits("center")
        p.get_by_label("更多管理").select_option("3")
        p.get_by_label("开启每日下班值班").check(timeout=4000)
        press("保存值班设置")
        saved("值班设置已保存")
        press("查看与管理")
        p.get_by_label("新增昵称（每行一个，可一次粘贴多人）").fill("设计师甲\n小吴")
        press("加入名单")
        saved("已新增 2 个昵称")
        press("观察设置")
        press("保存观察设置")
        saved("白天观察设置已保存")
        fits("duty")
        with console.purchase.store(str(here/"qa.sqlite")+".orders") as db:
            console.purchase.discovery.observe(db,dict(scan=dict(visible=3,dots=1,total=1,page=0,skipped=0,other=0),
                events=[["星光客户群","群聊",True,"有未读"]]))
        p.get_by_label("刷新通知记录").click(timeout=4000)
        press("查看问答")
        p.get_by_text("暂无记录",exact=True).first.wait_for(timeout=5000)
        fits("learning")
        p.once("dialog",lambda d:d.accept())
        p.get_by_role("button",name="删除 设计师甲",exact=True).click(timeout=9000)
        saved("已删除「设计师甲」")
        with console.purchase.store(str(here/"qa.sqlite")+".orders") as db:
            assert console.purchase.insights.staff(db)==["小吴"]
            assert all(g["staff"]==["小吴"] for g in console.purchase.discovery.state(db)["groups"])
        p.get_by_label("更多管理").select_option("4")
        fits("cases")
        print(width, "PASS admin, knowledge, records, binding, template, center, duty, staff and cases")
    assert not errs, errs
    p.close()
    tmp.cleanup()


with sync_playwright() as pw:
    b = pw.chromium.launch()
    check(b, 1320, True)
    check(b, 390, True)
    check(b, 1320, False)
    b.close()
