"""Confirmed WeCom room directory. Device observations never change management permissions."""
import purchase as p
from contract22 import check,group_name,MAX_ROOM,TARGETS

def base():
    return {str(i):dict(room=i,name=name,mode="原有规则",revision=0,first=0,staff=[],duty=False)
            for i,name in enumerate(TARGETS,1)}

def catalog(db):
    # Discovery owns classification. A legacy row can only come from a
    # verified group result or member pane. Never treat a list hint as a room.
    rows=p.cfg(db,"directory25",base())
    suppliers={r["group"] for r in p.parallel.profiles(db).values() if r.get("formal")}
    work_groups=p.reminder.formal_groups(db) | p.bag_reminder.formal_groups(db)
    for x in rows.values():
        if x["room"]<=4 or not verified(x):
            continue
        mode=("内部群" if x["name"]==p.center.group(db)
              else "进货群" if x["name"] in suppliers
              else "工作群" if x["name"] in work_groups
              else "客户群")
        duty=mode=="客户群"
        if x.get("mode")!=mode or x.get("duty")!=duty or x["revision"]<1:
            x.update(mode=mode,duty=duty,revision=x["revision"]+1)
            if x.get("status")=="已忽略":x["status"]=""
    return rows

def verified(x):
    return (4<x["room"]<=MAX_ROOM and group_name(x["name"]) and x["name"] not in TARGETS
            and x.get("proof") in ("群聊","群成员"))

def policy(db,compact=False):
    # Index 4 used to be the per-group staff list. Old workers still read it, so
    # it carries the global list. New workers ask for compact rows and read globalStaff.
    names=[] if compact else p.insights.staff(db)
    return {i:[x["name"],x["mode"],x["revision"],x["duty"],names]
            for i,x in catalog(db).items() if x["room"]>4}

def allowed(row):
    return row and verified(row) and row["mode"]=="客户群" and row["duty"] is True

def enabled(db):
    return [x["room"] for x in catalog(db).values() if allowed(x)]

def state(db):
    # Legacy admin desks show groups[].staff; it is the global list for every group.
    names=p.insights.staff(db)
    return dict(scan=p.cfg(db,"scan25",{}),groups=sorted((dict(row,staff=names) for row in catalog(db).values()),
        key=lambda x:(-x.get("first",0),x["room"])))

def observe(db,b,transaction=None):
    proofs={}
    rows=catalog(db)
    index={x["name"]:x for x in rows.values()}
    now=p.clock()
    scan=b["scan"]
    names=("visible","dots","other","total","page","skipped")
    check(type(scan) is dict and set(scan)-{"nav"}==set(names) and all(type(scan[k]) is int and 0<=scan[k]<=999 for k in names))
    if "nav" in scan:
        nav=scan["nav"]
        check(type(nav) is dict and set(nav)=={"direct","unknown","paused","detail"})
        check(all(type(nav[k]) is int and 0<=nav[k]<=limit for k,limit in
                  (("direct",9999999),("unknown",scan["dots"]),("paused",360))))
        check(type(nav["detail"]) is list and len(nav["detail"])<=min(nav["paused"],10))
        for item in nav["detail"]:
            check(type(item) is list and len(item)==4)
            room,kind,cause,seconds=item
            check(type(room) is int and 0<=room<=MAX_ROOM and kind in ("room","binding","probe"))
            check(cause in ("structure","query","name_count","no_match","no_section","title","members","changed"))
            check(type(seconds) is int and 1<=seconds<=1800)
    check(type(b["events"]) is list and len(b["events"])<=24)
    for event in b["events"]:
        check(type(event) is list and len(event) in (4,5))
        name,proof,unread,status=event[:4]
        if len(event)==5:
            check(proof=="群聊" and type(event[4]) is str and len(event[4])==16)
            proofs[name]=event[4]
        check(group_name(name) and type(unread) is bool)
        check(proof in ("群聊","群成员","列表","查看","定位") and status in ("","已查看","有新文字","人工发言","定位待复核","未确认群成员","消息待核对","有未读","已建立基线"))
        x=index.get(name)
        if x is None:
            check(proof in ("群聊","群成员"))
            if len(rows)>=MAX_ROOM:continue
            g=len(rows)+1
            x=dict(name=name,room=g,first=now,mode="客户群",duty=True,staff=[],revision=1,proof=proof)
            rows[str(g)]=index[name]=x
        if proof!="定位":x["seen"]=now
        if proof=="查看":
            x.update(checked=now,unread=False)
            if status in ("有新文字","人工发言"):x["latest"]=now
        elif proof!="定位":
            if unread:
                if not x.get("unread"):x["bursts"]=x.get("bursts",0)+1
                x["badge"]=now
            x["unread"]=unread
        if status:x["status"]=status
    p.put(db,"directory25",rows)
    if proofs:
        p.put(db,"directory25",catalog(db))
        p.parallel.activate(db,proofs,transaction)
        p.reminder.activate(db,proofs)
        p.bag_reminder.activate(db,proofs)
    p.put(db,"scan25",dict(scan,at=now,full=len(rows)>=MAX_ROOM))
    return dict(ok=True)

def configure(db,b,actor):
    # Legacy op=group25 from admin desks that still edit one group. They were
    # shown the global list for that group, so the edited list replaces it.
    g=b["room"]
    rows=catalog(db)
    x=rows.get(str(g))
    check(type(g) is int and g>4 and x and x["name"]==b["name"],"请选择已确认的新群")
    check(type(b["revision"]) is int and x["revision"]==b["revision"],"设置有变，请刷新")
    check(allowed(x) and set(b)=={"op","room","name","revision","staff"},"群聊自动识别，旧页面请刷新后再试")
    cfg=p.insights.settings(db)
    names=p.insights.checked_names(b["staff"],cfg["staff"])
    if names==cfg["staff"]:return dict(ok=True)
    p.log(db,"room25-"+str(g),"group25",actor)
    return p.insights.save(db,cfg,names,actor,"group25")
