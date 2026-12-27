"""One-shot after-hours acknowledgements. No transcript, name or model input."""
from datetime import datetime,timedelta,timezone
import re,json
import purchase as p
from contract22 import check,render,DUTY_TEXT

TZ=timezone(timedelta(hours=8))
DEFAULT=dict(enabled=False,start="20:00",end="09:00",style="standard",rooms=[1,2,3],
             skip=[],trial=0,revision=0)
HEALTH=("unknown","locked","background","missing","minimized","restoring","multiple","scale",
        "busy","title","layout","ready","input","draft","stopped","waiting","blocked","scroll",
        "wecom_restore_failed","composer_not_visible","editor_clear_failed")
WAIT=30

def settings(db):
    return p.cfg(db,"duty24",DEFAULT.copy())


def window(cfg,now):
    local=datetime.fromtimestamp(now,TZ)
    stamp=local.strftime("%H:%M")
    # The shift date is the evening when the shift started, including across New Year.
    day=(local-timedelta(days=int(stamp<cfg["end"]))).date().isoformat()
    live=cfg["enabled"] and (stamp>=cfg["start"] or stamp<cfg["end"]) and day not in cfg["skip"]
    trial=cfg["trial"]>now and not live
    phase="night" if stamp>=cfg["start"] else "dawn" if stamp<"06:00" else "morning"
    if trial:
        phase="night"
        day="test-"+str(cfg["trial"])
    key=p.digest([day,cfg["revision"]])[:32] if live or trial else ""
    return day,key,phase,trial


def state(db,private=False,compact=False):
    cfg=settings(db)
    now=p.clock()
    day,key,phase,trial=window(cfg,now)
    if p.center.session(db) or p.cfg(db,"paused",False):
        key=""
    entries=p.cfg(db,"duty24rows",{})
    rows={}
    for group,r in entries.items():
        if r["day"]!=day:continue
        rows[group]={k:r[k] for k in ("state","due","at","alertRef","replyRef") if k in r}
        if private and r["window"]==key:
            rows[group]["anchor"]=r["anchor"]
    rooms=[cfg["testRoom"]] if trial else cfg["rooms"]
    scoped=[g for g in rooms if room_ok(db,g)]
    if not trial:scoped.extend(p.discovery.enabled(db))
    data=dict(window=key,phase=phase,active=bool(key),trial=trial,rooms=scoped,rows=rows,
              now=now,revision=cfg["revision"])
    if private:
        # The worker compares the age of a first unread badge with this
        # server clock. A badge from before this shift cannot start a timer.
        data["shiftStart"]=int(datetime.strptime(day+" "+cfg["start"],"%Y-%m-%d %H:%M").replace(tzinfo=TZ).timestamp()) if key and not trial else 0
        # One global staff list for night takeover. Workers that send
        # X-Global-Staff get it once; older workers get it projected into the
        # legacy per-room "staff" map and directory policy[4].
        names=p.insights.staff(db)
        if compact:data["globalStaff"]=names
        data.update(directory=p.discovery.policy(db,compact),bindings={**p.parallel.requested(db),**p.bag_reminder.requested(db),**p.reminder.requested(db)},monitor=not p.center.session(db) and not p.cfg(db,"paused",False),staff={} if compact else {str(r["room"]):names for r in p.rooms(db)})
    if not private:
        data.update(config=cfg,templates=DUTY_TEXT,desktop=p.cfg(db,"desk24",{}),wait=WAIT)
    return data


def configure(db,b,actor):
    old=settings(db)
    check(old["revision"]==b["revision"],"值班设置已经变更，请刷新")
    cfg=dict(old)
    if b["op"]=="dutySave":
        for k in ("start","end"):
            check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",b[k]),"时间须为 HH:mm")
        check("12:00"<=b["start"] and b["end"]<="12:00" and b["end"]>"00:00" and b["start"]>b["end"],"请设置晚间开始、次日上午结束")
        check(type(b["enabled"]) is bool and b["style"] in DUTY_TEXT)
        rooms=b["rooms"]
        check(isinstance(rooms,list) and 1<=len(rooms)<=3 and all(type(v) is int and v in (1,2,3) for v in rooms)
              and len(rooms)==len(set(rooms)),"请选择一至三个测试群")
        skip=b.get("skip",[])
        check(isinstance(skip,list) and len(skip)<=32)
        for s in skip:
            check(datetime.strptime(s,"%Y-%m-%d").date().isoformat()==s,"停班日期格式错误")
        cfg.update(enabled=b["enabled"],start=b["start"],end=b["end"],rooms=sorted(rooms),style=b["style"],skip=skip,trial=0)
    else:
        check(b["op"]=="dutyTrial" and type(b["value"]) is bool)
        if b["value"]:
            check(not window(cfg,p.clock())[1] and not p.center.session(db) and not p.cfg(db,"paused",False),"已有值班或联调正在运行")
            check(b.get("room") in cfg["rooms"] and type(b.get("room")) is int)
            cfg["testRoom"]=b["room"]
        cfg["trial"]=p.clock()+1800 if b["value"] else 0
    cfg["revision"]+=1
    p.put(db,"duty24",cfg)
    p.log(db,"duty24",b["op"],actor)
    tick(db)
    return dict(ok=True)


def scope(cfg,trial,db):
    return [cfg["testRoom"]] if trial else cfg["rooms"]+p.discovery.enabled(db)


def room_ok(db,g):
    if g>4:return bool(p.discovery.allowed(p.discovery.catalog(db).get(str(g))))
    if g not in (1,2,3):return False
    room=p.rooms(db)[g-1]
    return room["enabled"] and room["role"]!="只读"


def update(db,g,r):
    entries=p.cfg(db,"duty24rows",{})
    entries[str(g)]=r
    p.put(db,"duty24rows",entries)


def cancel(db,g,r,reason):
    for key in ("alert","reply"):
        if r.get(key):
            db.execute("UPDATE jobs SET state='cancelled',reason=?,updated=? WHERE id=? AND state='queued'",
                       (reason,p.clock(),r[key]))
    r["state"]=reason
    update(db,g,r)


def tick(db):
    entries=p.cfg(db,"duty24rows",{})
    if not entries:return
    cfg=settings(db)
    now=p.clock()
    day,key,phase,trial=window(cfg,now)
    for group,r in entries.items():
        g=int(group)
        if r["state"] not in ("等待人工","待内部回读","待回群复核","待原群回读"):continue
        if r["window"]!=key or (g>4 and r.get("revision")!=p.discovery.catalog(db).get(group,{}).get("revision")) or g not in scope(cfg,trial,db) or not room_ok(db,g) or p.center.session(db) or p.cfg(db,"paused",False):
            cancel(db,g,r,"值班已结束")
        elif now>r["due"]+600:
            cancel(db,g,r,"复核超时")
        elif r["state"]=="待原群回读" and phase!=r.get("phase"):
            job=db.execute("SELECT state FROM jobs WHERE id=?",(r["reply"],)).fetchone()
            if job and job["state"]=="queued":
                cancel(db,g,r,"时段切换")
                r["state"]="待回群复核"
                update(db,g,r)


def enqueue(db,g,r,phase):
    no=p.cfg(db,"seq",2200)+1
    check(no<=9999)
    internal=phase=="notice"
    kind="值班提醒" if internal else "下班回复"
    field="alert" if internal else "reply"
    task=dict(room=4 if internal else g,kind=kind,origin="值班",vendor=0,items=[],ref=str(no),
              priority=3,format="值班",duty=dict(room=g,anchor=r["anchor"],window=r["window"],phase=phase,
              style=settings(db)["style"]))
    if g>4:
        task["duty"].update(group=p.discovery.catalog(db)[str(g)]["name"],revision=r["revision"])
    task["text"]=render(task)
    r[field]=p.center.append(db,task,r["batch"],kind+str(no),0,min(p.clock()+300,r["due"]+600))
    r[field+"Ref"]=str(no)
    r["state"]="待内部回读" if internal else "待原群回读"
    r["phase"]=phase
    r["spent"]=True
    update(db,g,r)


def signal(db,b):
    cfg=settings(db)
    now=p.clock()
    day,key,phase,trial=window(cfg,now)
    g=b["room"]
    check(key and b["window"]==key and not p.center.session(db) and not p.cfg(db,"paused",False))
    check(type(g) is int and g in scope(cfg,trial,db) and room_ok(db,g))
    if g>4:check(type(b.get("revision")) is int and b["revision"]==p.discovery.catalog(db)[str(g)]["revision"])
    anchor=b["anchor"]
    check(re.fullmatch(r"[0-9a-f]{32}",anchor))
    r=p.cfg(db,"duty24rows",{}).get(str(g),{})
    op=b["op"]
    if op=="dutyNew":
        if r.get("day")==day and (r.get("spent") or r.get("anchor")==anchor):
            return dict(ok=True)
        update(db,g,dict(day=day,window=key,anchor=anchor,revision=b.get("revision",0),state="等待人工",
                         at=now,due=now+WAIT,batch=p.secrets.token_hex(8)))
    else:
        check(r.get("window")==key and r["anchor"]==anchor)
        if op=="dutyStop":
            if r["state"] in ("等待人工","待内部回读","待回群复核","待原群回读"):
                cancel(db,g,r,"已接手或消息变化")
        else:
            check(op=="dutyCheck" and r["due"]<=now<r["due"]+600)
            if r["state"]=="等待人工":
                enqueue(db,g,r,"notice")
            elif r["state"]=="待回群复核":
                enqueue(db,g,r,phase)
    return dict(ok=True)


def verify(db,row,task):
    x=task["duty"]
    g=x["room"]
    cfg=settings(db)
    _,key,phase,trial=window(cfg,p.clock())
    r=p.cfg(db,"duty24rows",{}).get(str(g),{})
    check(key and not p.center.session(db) and key==x["window"]==r.get("window") and
          x["anchor"]==r["anchor"] and g in scope(cfg,trial,db) and room_ok(db,g) and
          r["due"]<=p.clock()<r["due"]+600 and task["text"]==render(task))
    if g>4:
        policy=p.discovery.catalog(db)[str(g)]
        check(policy["name"]==x["group"] and policy["revision"]==x["revision"]==r["revision"])
    if task["room"]==4:
        check(r["state"]=="待内部回读" and r.get("alert")==row["id"])
    else:
        parent=db.execute("SELECT state FROM jobs WHERE id=?",(r["alert"],)).fetchone()
        check(r["state"]=="待原群回读" and r.get("reply")==row["id"] and phase==x["phase"] and
              parent and parent["state"]=="confirmed")


def transition(db,row,new):
    task=json.loads(row["data"])
    if "duty" not in task:return
    g=task["duty"]["room"]
    r=p.cfg(db,"duty24rows",{}).get(str(g),{})
    internal=task["room"]==4
    if r.get("alert" if internal else "reply")!=row["id"]:return
    if new in ("review","unsent","expired","lookup_failed","cancelled"):
        r["state"]="待人工核对" if new=="review" else "已停止"
    elif new=="confirmed":
        if not internal:r["state"]="已回复"
        elif r["state"]=="待内部回读":r["state"]="待回群复核"
    elif new=="verified":r["state"]="人工已核实"
    else:return
    update(db,g,r)
