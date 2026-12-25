"""Read-only delivery metrics and admin-only, short-lived daytime observations."""
import re
import unicodedata
from datetime import datetime

import purchase as p
from contract22 import DUTY_TEXT, check

DAY=86400
KEEP=7*DAY
LINK=20*60
# One global list of internal staff and admins. It replaces the old
# per-group lists (16 names) and the daytime list (40 names).
STAFF_LIMIT=500
NAME_LIMIT=60


def init(db):
    db.execute("CREATE INDEX IF NOT EXISTS jobs_time34 ON jobs(created)")
    db.execute("""CREATE TABLE IF NOT EXISTS learning35(
        seq INTEGER PRIMARY KEY, token TEXT UNIQUE, room INTEGER, epoch TEXT, at INTEGER,
        kind TEXT, sender TEXT, body TEXT, parent INTEGER, state TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS learning_by_room ON learning35(room,seq)")
    db.execute("CREATE INDEX IF NOT EXISTS learning_age ON learning35(at)")
    db.execute("CREATE INDEX IF NOT EXISTS learning_thread ON learning35(parent)")


def expire(db,now):
    db.execute("DELETE FROM learning35 WHERE at<=?",(now-KEEP,))


def week(db,now):
    # A combined message is one delivery. Test routes are kept separate.
    first=p.assurance.midnight(now)-6*DAY
    def blank():
        return dict(total=0,sent=0,waiting=0,review=0,failed=0,formal=0)
    days={n:dict(blank(),day=p.assurance.day_label(n)) for n in range(first,first+KEEP,DAY)}
    vendors={}
    alljobs=blank()
    for row in db.execute("""SELECT created,state,reason,json_extract(data,'$.vendor') vendor,
        json_type(data,'$.supplier') formal FROM jobs WHERE created>=? AND created<?
        AND json_extract(data,'$.kind')='进货' AND json_extract(data,'$.origin')='自动'""",(first,first+KEEP)):
        status=row["state"]
        category=("sent" if status in ("confirmed","verified") or row["reason"]=="已人工发送" else
                  "waiting" if status in ("queued","reserved","submitted") else
                  "review" if status=="review" else "failed")
        v=row["vendor"]
        for bucket in (days[p.assurance.midnight(row["created"])],vendors.setdefault(v,dict(blank(),vendor=v)),alljobs):
            bucket["total"]+=1
            bucket[category]+=1
            bucket["formal"]+=int(row["formal"]=="object")
    for bucket in [alljobs,*vendors.values(),*days.values()]:
        closed=bucket["total"]-bucket["waiting"]
        bucket["rate"]=round(100*bucket["sent"]/closed,1) if closed else None
    faults=[dict(row) for row in db.execute("""SELECT reason,count(*) total,
        SUM(state='待处理') pending FROM fault232 WHERE created>=? AND created<?
        AND code NOT LIKE 'demo-%' GROUP BY reason ORDER BY total DESC,reason""",(first,first+KEEP))]
    return dict(start=first,summary=alljobs,days=list(reversed(days.values())),
                vendors=sorted(vendors.values(),key=lambda x:-x["total"]),faults=faults)


def deliveries(db,b):
    check(type(b["vendor"]) is int and b["vendor"]>0)
    pos=b["before"]
    check(type(pos) is int and pos>=0)
    since=p.assurance.midnight(p.clock())-6*DAY
    rows=db.execute("""SELECT rowid seq,created,state,data,reason FROM jobs
        WHERE created>=? AND created<? AND (?=0 OR rowid<?)
        AND json_extract(data,'$.kind')='进货' AND json_extract(data,'$.origin')='自动'
        AND json_extract(data,'$.vendor')=? ORDER BY rowid DESC LIMIT 21""",
        (since,since+KEEP,pos,pos,b["vendor"])).fetchall()
    import json
    return dict(rows=[dict(dict(x),data=json.loads(x["data"])) for x in rows[:20]],
                next=rows[19]["seq"] if len(rows)>20 else 0)


def settings(db):
    return p.cfg(db,"learning35",dict(revision=0,enabled=True,staff=[]))


def staff(db):
    return settings(db)["staff"]


def merge_names(*groups):
    # Lossless union: keep the first spelling of each normalised nickname.
    names={}
    for group in groups:
        for name in group or []:
            if type(name) is not str or not name.strip():
                continue
            names.setdefault(name_key(name),name.strip())
    return list(names.values())


def refresh_directory(db, rows):
    # Old workers use the group revision to discard pending replies.
    for row in rows.values():
        row["staff"]=[]
        if row["room"]>4:
            row["revision"]+=1
    p.put(db,"directory25",rows)


def migrate_staff(db):
    # Called inside store's BEGIN IMMEDIATE, before evaluating queued duty jobs.
    # Merges every legacy per-group list into the global list once, without a cap.
    if p.cfg(db,"staffUnified",False):
        return
    cfg=settings(db)
    rows=p.discovery.catalog(db)
    rooms=p.rooms(db)
    legacy=[row.get("staff",[]) for row in [*rows.values(),*rooms]]
    if any(legacy):
        cfg.update(staff=merge_names(cfg["staff"],*legacy),revision=cfg["revision"]+1)
        p.put(db,"learning35",cfg)
        refresh_directory(db,rows)
        for row in rooms:
            row["staff"]=[]
        p.put(db,"rooms",rooms)
    p.put(db,"staffUnified",True)


def policy(db,now):
    cfg=settings(db)
    shift=p.duty.settings(db)
    stamp=datetime.fromtimestamp(now,p.duty.TZ).strftime("%H:%M")
    active=(cfg["enabled"] and shift["end"]<=stamp<shift["start"] and shift["trial"]<=now
            and not p.cfg(db,"paused",False) and not p.center.session(db))
    return dict(active=active,revision=cfg["revision"],day=p.assurance.midnight(now))


def name_key(name):
    name=unicodedata.normalize("NFKC",name).strip()
    info=re.fullmatch(r"([^()]+)\(([^()]+)\)(@微信)?",name)
    if not info:return name
    base,role,badge=info.groups()
    return base+"("+re.sub(r"(?<=[\u3400-\u9fff])[:·](?=[\u3400-\u9fff])","·",role)+")"+(badge or "")


def valid(s,n):
    return type(s) is str and 0<len(s)<=n and s.strip()==s and s.isprintable()


def checked_names(names,old):
    # A migrated list may exceed the limit. Never force an admin to drop people.
    limit=max(STAFF_LIMIT,len(old))
    check(type(names) is list and len(names)<=limit and all(valid(x,NAME_LIMIT) for x in names),
          f"最多 {limit} 个昵称，每行一个，最长 {NAME_LIMIT} 字")
    check(len({name_key(x) for x in names})==len(names),"有重复的员工昵称")
    return names


def save(db,cfg,names,actor,op):
    old=settings(db)
    p.put(db,"learning35",dict(revision=old["revision"]+1,enabled=cfg["enabled"],staff=names))
    if names!=old["staff"]:
        # Daytime classification and night takeover read the same list.
        refresh_directory(db,p.discovery.catalog(db))
        p.duty.tick(db)
    p.log(db,"learning35",op,actor)
    return dict(ok=True)


def configure(db,b,actor):
    # op=learning35. Old clients send the full list; new clients may omit it.
    old=settings(db)
    check(type(b["revision"]) is int and b["revision"]==old["revision"],"设置已变更，请刷新")
    check(type(b["enabled"]) is bool)
    names=checked_names(b["staff"],old["staff"]) if "staff" in b else old["staff"]
    return save(db,dict(old,enabled=b["enabled"]),names,actor,"settings")


def edit_staff(db,b,actor):
    # op=staff35: add or remove names in the single global list.
    old=settings(db)
    check(type(b["revision"]) is int and b["revision"]==old["revision"],"名单已变更，请刷新")
    add,remove=b.get("add",[]),b.get("remove",[])
    check(type(add) is list and type(remove) is list and len(add)+len(remove)>0 and len(add)<=STAFF_LIMIT
          and len(remove)<=max(STAFF_LIMIT,len(old["staff"])),"请填写要新增或删除的昵称")
    check(all(valid(x,NAME_LIMIT) for x in add+remove),f"每行一个昵称，最长 {NAME_LIMIT} 字")
    gone={name_key(x) for x in remove}
    kept=[x for x in old["staff"] if name_key(x) not in gone]
    names=merge_names(kept,add)
    check(len(names)<=max(STAFF_LIMIT,len(old["staff"])),f"最多 {STAFF_LIMIT} 个昵称")
    if names==old["staff"]:
        return dict(ok=True)
    return save(db,old,names,actor,"staff")


def summary(db,now):
    rows=[dict(x) for x in db.execute("""SELECT room, MAX(at) recent, SUM(kind='客户') customers,
        SUM(kind='员工') staffCount, COUNT(DISTINCT CASE WHEN kind='员工' THEN parent END) pairs,
        SUM(kind='断档' OR state='待核对') uncertain FROM learning35 WHERE at>? GROUP BY room""",(now-KEEP,))]
    return dict(**settings(db),active=policy(db,now)["active"],groups=rows)


def page(db,b):
    g=b["room"]
    pos=b["before"]
    check(type(g) is int and type(pos) is int and pos>=0)
    check(p.discovery.allowed(p.discovery.catalog(db).get(str(g))),"仅可查看已核实的客户群")
    since=p.clock()-KEEP
    # Records contain OCR text only. Return the linked question with its reply on every page.
    rows=db.execute("""SELECT r.seq,r.at,r.kind,r.sender,r.body,r.state,r.parent,
        q.sender asker,q.body question,q.at asked FROM learning35 r LEFT JOIN learning35 q
        ON q.seq=r.parent AND q.room=r.room AND q.at>?
        WHERE r.at>? AND r.room=? AND (?=0 OR r.seq<?) ORDER BY r.seq DESC LIMIT 21""",
        (since,since,g,pos,pos)).fetchall()
    return dict(rows=[dict(x) for x in rows[:20]],next=rows[19]["seq"] if len(rows)>20 else 0)


def receive(db,b):
    now=p.clock()
    window=policy(db,now)
    g=b["room"]
    check(window["active"] and type(g) is int)
    row=p.discovery.catalog(db).get(str(g))
    check(p.discovery.allowed(row) and row["name"]==b["group"] and row["revision"]==b["revision"])
    check(type(b["config"]) is int and b["config"]==window["revision"])
    staff={name_key(s) for s in settings(db)["staff"]}
    events=b["events"]
    check(type(events) is list and 0<len(events)<=12)
    expire(db,now)
    for item in events:
        check(type(item) is list and len(item)==6)
        token,session,at,direction,sender,text=item
        check(all(type(x) is str and re.fullmatch("[a-f0-9]{32}",x) for x in (token,session)))
        check(type(at) is int and now-300<=at<=now+10 and policy(db,at)==window)
        check(direction in ("in","out","gap") and type(sender) is str and type(text) is str)
        if direction=="gap":
            check(sender==text=="")
        else:
            check((direction=="in" and valid(sender,80)) or (direction=="out" and not sender))
            check(0<len(text)<=1400 and text.strip()==text and all(c.isprintable() or c in "\r\n\t" for c in text))
        if db.execute("SELECT 1 FROM learning35 WHERE token=?",(token,)).fetchone():continue
        epoch=f'{session}/{window["day"]}/{row["revision"]}/{b["config"]}'
        if direction=="out" and (
            any(text==t for style in DUTY_TEXT.values() for t in style.values())
            or p.channel38.is_recent_bot_reply(db, g, text, at)
        ):
            direction="gap"
        if direction=="gap":
            db.execute("INSERT INTO learning35(token,room,epoch,at,kind,sender,body,state) VALUES(?,?,?,?,?,?,?,?)",
                       (token,g,epoch,at,"断档","","","未采集内容"))
            continue
        kind="员工" if direction=="out" or name_key(sender) in staff else "客户"
        if direction=="out":sender="本机人工"
        parent=None
        state="待观察" if kind=="客户" else "单独发言"
        if kind=="员工":
            recent=db.execute("""SELECT seq,kind,at,epoch,sender,parent,state FROM learning35
                WHERE room=? AND at>=? ORDER BY seq DESC LIMIT 31""",(g,at-LINK)).fetchall()
            waiting=[]
            for entry in recent:
                if entry["epoch"]!=epoch or entry["at"]>at or entry["kind"]=="断档":break
                if entry["kind"]=="员工":
                    if not waiting and entry["parent"] and at-entry["at"]<=120 and entry["sender"]==sender:
                        parent=entry["parent"]
                    break
                waiting.append(entry)
            if waiting:
                if len(waiting)>30 or len({name_key(x["sender"]) for x in waiting})>1:
                    state="待核对"
                else:
                    parent=waiting[0]["seq"]
                db.executemany("UPDATE learning35 SET state=? WHERE seq=?",
                    [("已接手" if parent else "待核对",x["seq"]) for x in waiting])
            if parent:state="候选问答"
        db.execute("""INSERT INTO learning35(token,room,epoch,at,kind,sender,body,parent,state)
                   VALUES(?,?,?,?,?,?,?,?,?)""",(token,g,epoch,at,kind,sender,text,parent,state))
    return dict(ok=True)
