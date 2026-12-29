"""Offline Chromium acceptance. Pass a directory with app.js + app.css bundled from
a React entry mounting PolarisPage at /admin/polaris and PurchasePage at /admin/purchase in #app. No network or device I/O.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_purchase import Purchases, p, console


def seed(t):
    t.confirm30(t.bind30())
    t.move24(5 * 86400)
    with p.store(t.path+".orders") as db:
        p.put(db,"device",dict(p.cfg(db,"device"),at=p.clock()))
    t.rows=[]
    t.run_scan()
    example = dict(p.parallel.example(),vendor=5,origin="单独进货")
    t.rows = []
    for i, title in enumerate(["山岚礼盒", "春日茶礼", "青瓷双罐", "云锦礼盒", "松月茶礼"]):
        t.rows.append(dict(example, title=title, id=100+i, ts=p.clock(), doc=f"IN{100+i:017}"))
        t.run_scan()
        t.move24(15)
        t.poll33()
    t.poll33()
    with console.transaction(t.path) as q:
        q("UPDATE polaris_device SET version='0.37.1'")
    t.c.application.config["RELEASES"] = lambda: {"build": dict(version="0.37.1")}
    with p.store(t.path+".orders") as db:
        p.put(db,"device",dict(p.cfg(db,"device"),editor36=True,qianniu=True,reminderCycle=True))
        rows=db.execute("SELECT * FROM jobs WHERE state='queued' AND json_type(data,'$.receipt') IS NOT NULL ORDER BY rowid DESC").fetchall()
        assert len(rows)==5, len(rows)
        p.put(db,"center23",dict(p.center.config(db),issue=False,sent=False,posted=False))
        for row,code in zip(rows,["draft_ocr_mismatch","editor_busy","route_rev"]):
            p.transition(db,row,"unsent",code)
        p.transition(db,rows[-1],"confirmed")
        p.put(db,"center23",dict(p.center.config(db),issue=True,sent=True))
        cfg=p.reminder.settings(db)
        cfg.update(target_group="UV制作群",room=6,formal=True,proved=True,enabled=True,revision=3,room_revision=1,scope="uv_only")
        for slot,hour in zip(["morning","evening","night"],["08:30","13:00","18:30"]):
            cfg["slots"][slot]["time"]=hour
        p.put(db,"reminder37",cfg)
        directory=p.discovery.catalog(db)
        directory["6"]=dict(room=6,name="UV制作群",mode="工作群",duty=False,proof="群聊",revision=1,first=p.clock())
        p.put(db,"directory25",directory)
        for i,(slot,amount) in enumerate([("night",16),("evening",21),("morning",28)]):
            at=p.clock()-[5545,25345,41545][i]
            db.execute("""INSERT INTO work_reminder_runs(id,biz_date,slot,target_group,scope,status,item_count,created_at,updated_at)
                VALUES(?,?,?,'UV制作群','uv_only','confirmed',?,?,?)""",(str(i),"2026-12-26",slot,amount,at,at))


def check(browser, width, bundle):
    t=Purchases()
    t.setUp()
    page=browser.new_page(viewport=dict(width=width,height=820),device_scale_factor=2,timezone_id="Asia/Shanghai")
    page.set_default_timeout(5000)
    errors=[]
    posts=[]
    page.on("pageerror",lambda error: errors.append(str(error)))
    page.on("dialog",lambda dialog: dialog.accept())

    def respond(route):
        req=route.request
        if req.url.startswith("https://offline.invalid/admin/"):
            route.fulfill(content_type="text/html",body='<meta charset="utf-8"><body style="margin:0"><div id="app"></div></body>')
        elif req.url.endswith(("/api/polaris/knowledge","/api/polaris/overview","/api/polaris/releases")):
            assert req.method=="GET"
            result=t.c.get(req.url.removeprefix("https://offline.invalid"))
            assert result.status_code==200
            route.fulfill(body=result.data,content_type="application/json")
        elif req.url.endswith(t.api):
            if req.method=="POST":
                payload=req.post_data_json
                posts.append(payload["op"])
                assert payload["op"] in ("bagReminderSave","bagReminderPreview","qianniuPrintSave","batchComplete","casePreview","caseRetry")
                result=t.c.post(t.api,json=payload,headers=t.header)
            else:
                result=t.c.get(t.api)
            if result.status_code!=200:
                errors.append(result.get_data(as_text=True))
            route.fulfill(status=result.status_code,body=result.data,content_type="application/json")
        else:
            route.abort()

    def flat():
        nav=page.locator(".pl-shell > nav")
        assert nav.count()==1 and page.locator(".ops31 nav").count()==0
        tabs=nav.locator("button")
        assert tabs.all_text_contents()==["消息队列","UV 定时提醒","提袋丝印定时提醒","千牛清单","设备与规则","知识库"]
        assert len(set(tabs.evaluate_all("els=>els.map(el=>el.offsetTop)")))==1
        assert page.get_by_text("设备与规则",exact=True).count()==1
        assert not page.get_by_text("通知中心",exact=True).count()
        assert page.evaluate("document.documentElement.scrollWidth")<=width

    def shot(name):
        flat()
        assert page.evaluate("document.documentElement.scrollWidth")<=width, (width,name)
        if width==1280 or name=="flat-full":
            suffix="-mobile" if width==375 else ""
            page.screenshot(path=str(Path(tempfile.gettempdir())/f"web-notify-{name}{suffix}.png"),full_page=True)

    def click(label):
        page.get_by_role("button",name=label,exact=True).first.click()
    try:
        seed(t)
        page.route("**/*",respond)
        for route in ("purchase","polaris"):
            page.goto("https://offline.invalid/admin/"+route)
            page.add_style_tag(path=bundle/"app.css")
            page.add_script_tag(path=bundle/"app.js")
            page.get_by_text("草稿回读校验未通过",exact=True).wait_for()
            flat()
        page.get_by_text("草稿回读校验未通过",exact=True).wait_for()
        page.get_by_label("全选当前异常").check()
        assert page.locator(".n-job input:checked").count()==3
        shot("flat-full")
        click("UV 定时提醒")
        page.get_by_text("正式群 · 已核实",exact=True).wait_for()
        shot("flat-uv")
        click("修改群与时段")
        assert page.get_by_placeholder("填写企业微信群全名").input_value()=="UV制作群"
        assert page.evaluate("document.documentElement.scrollWidth")<=width
        click("取消修改")
        click("提袋丝印定时提醒")
        page.get_by_text("尚未选择目标群",exact=True).wait_for()
        page.locator(".o-preview-fold > summary").click()
        assert page.get_by_role("button",name="立即试发一次").is_disabled()
        click("修改群与时段")
        page.get_by_text("仅含提袋丝印工单",exact=True).first.wait_for(state="attached")
        page.get_by_label("晨间排产时间").fill("08:30")
        click("保存工作提醒设置")
        page.get_by_text("08:30",exact=True).wait_for()
        assert page.get_by_role("button",name="立即试发一次").is_disabled()
        with patch.object(p.bag_reminder,"fetch_summary",return_value=dict(reminder=dict(
                unmade_total=2,cycle_made=3,unmade_items=[
                    dict(customer_name="示例茶庄",color="墨绿",quantity="120"),
                    dict(customer_name="山水茶行",quantity="60只")]))):
            page.locator('select:has(option[value="night"])').select_option("night")
            click("预览文案")
            page.get_by_text("1. 示例茶庄（墨绿）×120个",exact=False).wait_for()
            page.get_by_text("2. 山水茶行×60只",exact=False).wait_for()
        shot("flat-bag")
        click("千牛清单")
        page.get_by_text("尚无采集数据",exact=False).wait_for()
        assert page.get_by_role("button",name="试发千牛清单").is_disabled()
        page.get_by_label("过期分钟数").fill("15")
        click("保存千牛设置")
        page.get_by_text("千牛清单设置已保存").wait_for()
        shot("flat-qianniu")
        click("设备与规则")
        assert page.get_by_text("v0.37.1",exact=True).count()==2
        shot("flat-device")
        page.locator(".pl-management>summary").click()
        page.get_by_label("等待分钟").wait_for()
        flat()
        page.locator(".pl-management>summary").click()
        with console.transaction(t.path) as q:
            q("UPDATE polaris_device SET version='0.37.2'")
        click("刷新通知记录")
        page.locator(".n-grid").get_by_text("v0.37.2",exact=True).wait_for()
        click("知识库")
        page.locator(".pkb h2").wait_for()
        flat()
        click("消息队列")
        click("异常 (3)")
        page.get_by_label("全选当前异常").check()
        page.locator(".n-job input").first.uncheck()
        click("批量标为已完成（已选 2 条）")
        page.get_by_text("异常 (1)",exact=True).wait_for()
        click("重新发送")
        page.get_by_text("异常 (0)",exact=True).wait_for()
        assert posts==["bagReminderSave","bagReminderPreview","qianniuPrintSave","batchComplete","casePreview","caseRetry"],posts
        assert not errors,errors
        print(width,"PASS",posts)
    except Exception:
        print(errors,posts,page.locator("body").inner_text()[:650])
        raise
    finally:
        page.close()
        t.doCleanups()


if __name__=="__main__":
    with sync_playwright() as pw, patch.object(p.bag_reminder,"env_status",return_value=dict(ready=True)), patch.object(p.reminder,"env_status",return_value=dict(ready=True)), patch.dict(os.environ,POLARIS_STABLE_MANIFEST="missing"):
        browser=pw.chromium.launch()
        for width in (1280,375):
            check(browser,width,Path(sys.argv[1]))
        browser.close()
