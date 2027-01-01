"""Independent read-only ERP reconciliation, health and bounded preflight retries."""
from collections import defaultdict
from datetime import datetime
import json
import threading
import time

import purchase as p
from contract22 import ROOMS, check, matches_stored

DAY = 86400
GRACE = 90
COUNTERS = ("sent", "waiting", "failed", "missing", "mismatch", "duplicate")
RETRY = (45, 120)
WORK_RETRY = (30, 45, 60)
DAILY_RETRY = (45, 120)


def formal_work(task):
    work = task.get("work_reminder") or {}
    return (task.get("origin") == "工作提醒" and work.get("formal") is True
            and work.get("is_test") is False and not task.get("trial"))


def daily_report(task):
    return (task.get("origin") == "内部" and task.get("room") == 4
            and task.get("kind") == "进货日报" and "report33" in task and not task.get("trial"))


def lookup_alert(task):
    return formal_work(task) or daily_report(task)


INCIDENTS = {"missing": "进货漏发", "mismatch": "进货差异", "duplicate": "疑似重复",
             "failed": "进货未送达"}


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS retries33(
        id TEXT PRIMARY KEY, attempts INTEGER NOT NULL, due INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS editor_entry33(
        id TEXT PRIMARY KEY, entered INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reports33(
        code TEXT PRIMARY KEY, job TEXT UNIQUE, payload TEXT NOT NULL, created INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS audit33(
        day INTEGER PRIMARY KEY, checked INTEGER NOT NULL, body TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS routes33(
        at INTEGER PRIMARY KEY, body TEXT NOT NULL)""")


def midnight(now):
    return (now+28800)//DAY*DAY-28800


def day_label(day):
    return datetime.fromtimestamp(day,p.parallel.TZ).strftime("%Y-%m-%d")


def remember(db, routes, at):
    # Retain effective windows. Rebinding must not reclassify old deliveries.
    keys=("mode","floor","since","group","formal","room","revision")
    policy={k:{field:v[field] for field in keys if field in v} for k,v in routes.items()}
    db.execute("INSERT OR REPLACE INTO routes33 VALUES(?,?)",(at,p.enc(policy)))


def bootstrap(db,now):
    """Seed the first local day from saved templates, then overlay actual proof times."""
    day=midnight(now)
    policies={}
    events=[]
    for rec in db.execute("SELECT target,created,body FROM templates22 WHERE target>0 ORDER BY revision"):
        row=json.loads(rec["body"])
        if all(k in row for k in ("group","mode","since","floor")):
            events.append((max(day,rec["created"]),str(rec["target"]),row))
    current=p.parallel.profiles(db)
    for key,row in current.items():
        if row.get("formal") and row.get("room") and row["mode"]=="all":
            events.append((max(day,row["since"]),key,row))
        elif not any(k==key for _,k,_ in events):
            events.append((max(day,row["since"]),key,row))
    for at,key,row in sorted(events,key=lambda entry:entry[0]):
        policies[key]=row
        remember(db,policies,at)
    remember(db,current,now)
    p.put(db,"start33",now)


def history(db,day):
    records=db.execute("""SELECT * FROM routes33 WHERE at<? AND (at>=? OR
        at=(SELECT MAX(at) FROM routes33 WHERE at<?)) ORDER BY at DESC""",(day+DAY,day,day))
    return [(r["at"],json.loads(r["body"])) for r in records]


def policy_at(policies,row):
    for at,routes in policies:
        if at<=row["ts"]:
            rule=routes.get(str(row["vendor"]))
            if (rule and rule["mode"] in ("all","sales") and row["id"]>rule["floor"]
                    and row["ts"]>=rule["since"]
                    and (rule["mode"]=="all" or row["origin"]=="开单补货")):
                return rule
            break
    return None


def retry(db,row,task,op):
    # Never retry a send, multi-match, expired order or any task that entered the editor.
    if (op not in ("missing","unresolved") or task.get("trial") or row["grant_at"] != 0
            or row["state"] != "queued" or db.execute(
                "SELECT 1 FROM editor36 WHERE job=? UNION ALL SELECT 1 FROM editor_entry33 WHERE id=?",
                (row["id"], row["id"])).fetchone()):
        return False
    if formal_work(task):
        try:
            p.check_binding(db, task)
            p.reminder_module(task).verify(db, row, task)
        except ValueError:
            return False
        delays = WORK_RETRY
    elif daily_report(task):
        try:
            p.check_binding(db, task)
            verify_report(db, row, task)
            check(p.cfg(db, "device", {}).get("ops33"))
            check(task.get("center31", dict(room=4, group=p.center.CENTER, revision=0)) == p.center.target(db))
        except ValueError:
            return False
        delays = DAILY_RETRY
    elif task.get("origin") == "自动" and task.get("receipt") and p.cfg(db,"device",{}).get("ops33"):
        delays = RETRY
    else:
        return False
    old=db.execute("SELECT * FROM retries33 WHERE id=?",(row["id"],)).fetchone()
    now=p.clock()
    n=old["attempts"] if old else 0
    if n>=len(delays) or row["until"]<=now+delays[n]+45:
        return False
    due=now+delays[n]
    db.execute("INSERT OR REPLACE INTO retries33 VALUES(?,?,?)",(row["id"],n+1,due))
    db.execute("UPDATE jobs SET reason=?,updated=? WHERE id=?",
               ("定位待复核，第%d次将在%s重查群名"%(n+1,datetime.fromtimestamp(due,p.parallel.TZ).strftime("%H:%M:%S")),now,row["id"]))
    p.log(db,row["id"],"defer-"+op)
    return True


def item_keys(task):
    return task.get("receipt_ids",[task.get("receipt_id")])


def check_owner(db,task):
    if task.get("origin")!="自动" or "receipt_id" not in task:
        return
    keys=item_keys(task)
    check(len(keys)==len(task["items"])==len(set(keys)))
    for key in keys:
        found=db.execute("""SELECT COALESCE(r.job,m.job) AS job FROM parallel_run r
            LEFT JOIN joined29 m ON r.item=m.item WHERE r.item=?""",(key,)).fetchone()
        check(found and found["job"]==task["id"],"进货明细与发送任务不符")


def matches(row,detail,t,rule):
    # Validate the exact item inside a combined message, including quantity and pack conversion.
    if not row or not detail or row["issue"] or not rule:
        return False
    try:
        if any(row[k]!=detail[k] for k in ("doc","origin","vendor","code","title","qty","color","unit","pack","warehouse")):
            return False
        i=item_keys(t).index(row["id"])
        receipt=([t["receipt"]]+t.get("more",[]))[i]
        expected=([row["code"],row["qty"],row["unit"]],p.parallel.clean(row["title"]),
                  p.parallel.clean(row["color"]),p.parallel.clean(row["warehouse"]).removesuffix("仓库"),row["pack"])
        actual=(t["items"][i],receipt["title"],receipt["color"],receipt["warehouse"],receipt["pack"])
        if rule.get("formal"):
            dest=t.get("supplier",{}).get("group")
            # Directory revisions can change between ERP confirmation and enqueue.
            # Compare the verified room and group, not the metadata generation.
            if t["room"]!=rule["room"] or t["supplier"]["revision"]<=0:
                return False
        else:
            dest=ROOMS[t["room"]-1] if 1<=t["room"]<=3 and "supplier" not in t else None
        return (t["vendor"]==row["vendor"] and actual==expected and dest==rule["group"]
                and matches_stored(t))
    except (ValueError,KeyError,IndexError,TypeError):
        return False


def reconcile(db,day,rows,now):
    end=day+DAY
    policies=history(db,day)
    lines={x["id"]:x for x in rows if day<=x["ts"]<end}
    runs={}
    evidence=defaultdict(list)
    # A manually approved replacement belongs to the original ERP day,
    # even when queued days later. Retain the policy approved at preview.
    replacements={r["job"]:r for r in db.execute(
        "SELECT * FROM resend WHERE receipt_at>=? AND receipt_at<?",(day,end))}
    replaced={r["previous"] for r in replacements.values() if r["previous"]}
    for r in db.execute("""SELECT item,detail,job FROM parallel_run
        WHERE mode='自动' AND ((created>=? AND created<?) OR job IN
        (SELECT job FROM resend WHERE receipt_at>=? AND receipt_at<?))""",(day,end+1800,day,end)):
        detail=json.loads(r["detail"])
        if day<=detail["ts"]<end:
            runs[r["item"]]=detail
    for j in db.execute("""SELECT j.id,j.data,j.state,j.reason FROM jobs j
        LEFT JOIN resend r ON r.job=j.id
        WHERE ((j.created>=? AND j.created<? AND r.job IS NULL) OR (r.receipt_at>=? AND r.receipt_at<?))
        AND json_extract(j.data,'$.origin')='自动'""",(day,end+1800,day,end)):
        if j["id"] in replaced and j["state"] in ("expired","lookup_failed","unsent","cancelled") and j["reason"]!="已人工发送":
            continue
        t=json.loads(j["data"])
        if t.get("kind")=="进货":
            for item in item_keys(t):
                evidence[item].append((j,t))
    report=dict.fromkeys(COUNTERS,0)
    report.update(day=day_label(day))
    notices=set()
    new=[]
    excluded=0
    for key in sorted(set(lines)|set(runs)):
        row=lines.get(key)
        detail=runs.get(key)
        d=row or detail
        rule=policy_at(policies,d)
        jobs=evidence.get(key,[])
        if not detail and not jobs and not rule:
            excluded+=1
            continue
        if len(jobs)>1:
            status="duplicate"
        elif not jobs:
            status="failed" if detail or d["issue"] else "missing"
            if not detail and now-d["ts"]<GRACE:
                status="waiting"
        else:
            j,t=jobs[0]
            if j["id"] in replacements:
                rule=json.loads(replacements[j["id"]]["policy"])
            notices.add(j["id"])
            if row is None and now-d["ts"]<GRACE:
                # Concurrent commit between the ERP snapshot and SQLite read.
                status="waiting"
            elif not matches(row,detail,t,rule):
                status="mismatch"
            elif j["state"] in ("confirmed","verified") or j["reason"]=="已人工发送":
                status="sent"
            elif j["state"] in ("queued","reserved","submitted"):
                status="waiting"
            else:
                status="failed"
        report[status]+=1
        if status=="sent":
            db.execute("""UPDATE fault232 SET state='已恢复',revision=revision+1,updated=?
                WHERE code IN (?,?,?) AND state='待处理'""",
                (now,"audit-%s-missing"%key,"audit-%s-mismatch"%key,"audit-%s-failed"%key))
        if status not in INCIDENTS or d["ts"]<p.cfg(db,"start33",now):
            continue
        if status=="failed" and db.execute("SELECT 1 FROM fault232 WHERE code=? OR job=?",
                ("item-"+str(key),jobs[0][0]["id"] if jobs else "")).fetchone():
            continue
        code="audit-%s-%s"%(key,status)
        if not db.execute("SELECT 1 FROM fault232 WHERE code=?",(code,)).fetchone():
            p.center.register(db,code,INCIDENTS[status],dict(d,ref=d["doc"]),alert=False)
            new.append(key)
    body=dict(report,excluded=excluded,notices=len(notices),total=sum(report[k] for k in COUNTERS))
    db.execute("INSERT OR REPLACE INTO audit33 VALUES(?,?,?)",(day,now,p.enc(body)))
    if new and p.center.config(db)["issue"]:
        queue_report(db,"audit-"+str(day)+"-"+str(new[0])+"-"+str(now),"进货核对提醒",report,now)
    return report


def queue_report(db,code,kind,counts,now):
    if db.execute("SELECT 1 FROM reports33 WHERE code=?",(code,)).fetchone():
        return
    # Defer until a capable device is available. Old workstations keep processing orders.
    db.execute("INSERT INTO reports33 VALUES(?,NULL,?,?)",
               (code,p.enc(dict(kind=kind,report33=counts)),now))


def deliver_reports(db,now):
    device=p.cfg(db,"device",{})
    if (not device.get("ops33") or now-device["at"]>22 or p.cfg(db,"paused",False)
            or p.center.session(db)):
        return
    for r in db.execute("SELECT * FROM reports33 WHERE job IS NULL AND created>? ORDER BY created",(now-12*3600,)):
        task=json.loads(r["payload"])
        if task["kind"]=="进货核对提醒":
            latest=db.execute("SELECT body FROM audit33 WHERE day=?",(int(r["code"].split("-")[1]),)).fetchone()
            if latest:
                body=json.loads(latest["body"])
                if not any(body[k] for k in INCIDENTS):
                    db.execute("UPDATE reports33 SET job='skipped-'||code WHERE code=?",(r["code"],))
                    continue
        if not report_enabled(db,task):
            db.execute("UPDATE reports33 SET job='skipped-'||code WHERE code=?",(r["code"],))
            continue
        seq=p.cfg(db,"seq",2200)+1
        task.update(room=4,items=[],ref=str(seq),vendor=0,priority=9,format="内部",origin="内部")
        key=p.center.append(db,task,p.secrets.token_hex(8),r["code"],0,now+1800,now)
        db.execute("UPDATE reports33 SET job=? WHERE code=?",(key,r["code"]))


def report_enabled(db,task):
    return p.cfg(db,"daily33",True) if task["kind"]=="进货日报" else p.center.config(db)["issue"]


def verify_report(db,row,task):
    entry=db.execute("SELECT * FROM reports33 WHERE job=?",(row["id"],)).fetchone()
    check(entry and report_enabled(db,task) and entry["code"]==row["ord"])
    check(json.loads(entry["payload"])==dict(kind=task["kind"],report33=task["report33"]))


def telemetries(b):
    if "health33" not in b:
        return {}
    h=b["health33"]
    check(type(h) is dict and h.get("drained", 0) in (0, 1) and set(h)-{"layout", "drained"}=={"v","age","pending","restarts","uptime"})
    if "layout" in h:
        detail=h["layout"]
        check(type(detail) is dict and set(detail)=={"reason","mask","failures"})
        check(detail["reason"] in ("window","composer","tripped"))
        check(type(detail["mask"]) is int and -1<=detail["mask"]<=15)
        check(type(detail["failures"]) is int and 0<=detail["failures"]<=3)
        check((detail["reason"]=="tripped")==(detail["failures"]==3))
    check(h["v"] in ("0.33.0","0.35.0","0.35.1","0.35.2","0.35.3") and all(type(v) is int and 0<=v<10**9 for k,v in h.items() if k not in ("v","layout")))
    return h


LAYOUT_SIGNALS={
    "window":"企微外框尺寸或位置异常",
    "composer":"企微底部输入框缺失或被遮挡",
    "tripped":"企微输入框自愈连续失败 3 次，已熔断保号",
}


def diagnose(db,now):
    device=p.cfg(db,"device",{})
    d=p.cfg(db,"desk24",{})
    scan=p.cfg(db,"scan22",{})
    health=device.get("health33",{})
    uptime=health.get("uptime",0)
    age=now-device.get("at",now)
    if age>90:return "设备离线"
    if scan and (not scan["ok"] or now-scan["at"]>100):return "进货扫描异常"
    if now-p.cfg(db,"start33",now)>450 and now-p.cfg(db,"auditPulse33",0)>450:return "对账服务异常"
    if p.cfg(db,"paused",False):return ""
    reason=d.get("layout",{}).get("reason")
    if reason in LAYOUT_SIGNALS:return LAYOUT_SIGNALS[reason]
    if d.get("status")=="composer_not_visible":return LAYOUT_SIGNALS["composer"]
    if d.get("status")=="wecom_restore_failed":return LAYOUT_SIGNALS["window"]
    if uptime>90 and health.get("pending",0)>0:return "回执等待上传"
    if d.get("status") in ("missing","locked","multiple","background","scale","layout","draft","busy","title","blocked","scroll","minimized","restoring"):
        return {"missing":"企微未运行或未登录","locked":"B 电脑已锁定","multiple":"多个企微窗口",
                "background":"企微未在前台","scale":"企微缩放异常","layout":"企微布局异常",
                "draft":"输入框有草稿","busy":"输入框被占用","title":"企微群名未识别",
                "blocked":"企微操作被拦截","scroll":"聊天未在底部","minimized":"企微已最小化","restoring":"企微恢复中"}[d["status"]]
    if health.get("age",0)>120 and d.get("status")!="input":return "企微读取停滞"
    return ""


def monitor(db,now):
    # The website must still be able to warn while the B desktop cannot send.
    p.center.check_connection(db)
    p.insights.expire(db,now)
    remaining = max(0, 9999 - p.cfg(db, "seq", 2200))
    if remaining <= 200:
        p.center.register(db, "capacity-four", "四位通知编号余量不足",
                          dict(title="请确认工位已升级至 0.37.19 或更高版本", remaining=remaining), alert=False)
    db.execute("""UPDATE fault232 SET state='已恢复',updated=?,revision=revision+1
                  WHERE code LIKE 'stall-%' AND state='待处理'
                  AND NOT EXISTS(SELECT 1 FROM jobs WHERE id=fault232.job AND state='queued')""", (now,))
    if not p.cfg(db, "paused", False) and p.cfg(db, "cool", 0) <= now:
        for row in db.execute("""SELECT id,updated FROM jobs WHERE state='queued' AND updated<=?
                  AND NOT EXISTS(SELECT 1 FROM retries33 WHERE id=jobs.id AND due>?)
                  AND NOT EXISTS(SELECT 1 FROM editor36 WHERE job=jobs.id AND due>?)""", (now-180,now,now)):
            p.center.register(db, "stall-"+row["id"], "任务超过三分钟未推进",
                              dict(title="请检查本单定位与输入状态", since=row["updated"]),
                              job=row["id"], alert=False)
    signal=diagnose(db,now)
    prior=p.cfg(db,"condition33",{})
    if prior.get("name")!=signal:
        if prior.get("key"):
            db.execute("""UPDATE fault232 SET state='已恢复',updated=?,revision=revision+1
                WHERE code=? AND state='待处理'""",(now,prior["key"]))
        prior=dict(name=signal,since=now)
    if signal and not prior.get("key") and (signal in ("设备离线",LAYOUT_SIGNALS["tripped"]) or now-prior["since"]>=90):
        if signal!="设备离线":
            prior["key"]="health-"+str(prior["since"])
            title=p.explain(signal)["action"] if signal in LAYOUT_SIGNALS.values() else "检查 B 工位与网站状态"
            p.center.register(db,prior["key"],signal,dict(title=title),alert=False)
        prior["raised"]=True
    p.put(db,"condition33",prior)


def snapshot(db):
    now=p.clock()
    day=midnight(now)
    records=[dict(json.loads(r["body"]),at=r["checked"]) for r in
             db.execute("SELECT * FROM audit33 WHERE day>=? ORDER BY day DESC",(day-DAY,))]
    condition=p.cfg(db,"condition33",{})
    latest=db.execute("""SELECT j.state,j.updated FROM reports33 r JOIN jobs j ON r.job=j.id
        WHERE r.code LIKE 'daily-%' ORDER BY r.created DESC LIMIT 1""").fetchone()
    return dict(fourDigitRemaining=max(0,9999-p.cfg(db,"seq",2200)),watchdog=p.cfg(db,"watchdog",[]),today=day_label(day),reports=records,daily=p.cfg(db,"daily33",True),
                last=dict(latest) if latest else {},alert=condition.get("name","") if condition.get("raised") else "",
                layoutProblem=p.explain(condition["name"]) if condition.get("name") in LAYOUT_SIGNALS.values() else None,
                since=condition.get("since",0),retry=db.execute("""SELECT count(*) FROM retries33 t
                JOIN jobs j ON t.id=j.id WHERE j.state='queued'""").fetchone()[0],
                auditOK=now-p.cfg(db,"auditPulse33",0)<450)


def reconcile_period(path,tr,day,now):
    rows=p.parallel.read(tr,period=(day,min(day+DAY,now+1)))
    with p.store(path) as db:
        report=reconcile(db,day,rows,now)
        if day<midnight(now) and p.cfg(db,"daily33",True):
            queue_report(db,"daily-"+str(day),"进货日报",report,now)
        p.put(db,"auditPulse33",now)


def run_once(path,tr,now):
    day=midnight(now)
    with p.store(path) as db:
        if not p.cfg(db,"start33"):
            bootstrap(db,now)
        started=p.cfg(db,"start33")
        monitor(db,now)
        last=db.execute("SELECT checked FROM audit33 WHERE day=?",(day,)).fetchone()
        yesterday=db.execute("SELECT checked FROM audit33 WHERE day=?",(day-DAY,)).fetchone()
    try:
        with p.store(path) as db:
            deliver_reports(db,now)
    except Exception as ex:
        print("reports33", type(ex).__name__, flush=True)
    try:
        p.qianniu_print.tick(path, now)
    except Exception as ex:
        print("qianniu_print", type(ex).__name__, flush=True)
    try:
        p.reminder.tick(path, now)
    except Exception as ex:
        print("reminder37", type(ex).__name__, flush=True)
    try:
        p.bag_reminder.tick(path, now)
    except Exception as ex:
        print("bag_reminder", type(ex).__name__, flush=True)
    if day>midnight(started) and now-day>=9*3600 and (not yesterday or yesterday[0]<day+9*3600):
        reconcile_period(path,tr,day-DAY,now)
    if not last or now-last[0]>=180:
        reconcile_period(path,tr,day,now)


def start(path,tr):
    def work():
        while True:
            try:
                run_once(path,tr,p.clock())
            except Exception as ex:
                # No ERP contents or credentials in the system log. No automatic resend here.
                print("assurance33",type(ex).__name__,flush=True)
            time.sleep(20)
    threading.Thread(target=work,name="polaris-assurance",daemon=True).start()
