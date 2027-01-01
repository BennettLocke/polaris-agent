"""Event-specific notices and a bounded two-message rehearsal in the Polaris outbox."""
import json
from datetime import datetime, timezone, timedelta
import purchase as p
from contract22 import ROOMS, CENTER, DEFAULT_TEMPLATE, EVENTS, FAULTS, TARGETS, field, check, render

DEFAULT = dict(sent=False, posted=False, issue=False, style="厂家优先", revision=0)
TZ = timezone(timedelta(hours=8))


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fault232(
        code TEXT PRIMARY KEY, created INTEGER, updated INTEGER, reason TEXT, detail TEXT,
        state TEXT DEFAULT '待处理', job TEXT, alert TEXT, actor INTEGER DEFAULT 0, revision INTEGER DEFAULT 1)""")
    db.execute("CREATE INDEX IF NOT EXISTS fault232_by_status ON fault232(state,updated)")
    db.execute("""CREATE TABLE IF NOT EXISTS notice23(
        parent TEXT NOT NULL, event TEXT NOT NULL, child TEXT UNIQUE, reason TEXT NOT NULL,
        created INTEGER NOT NULL, PRIMARY KEY(parent,event))""")


def config(db):
    return p.cfg(db, "center23", DEFAULT)


def session(db):
    return p.cfg(db, "pilot23", {})


def group(db):
    return p.cfg(db,"internalGroup31",CENTER)


def target(db):
    name=group(db)
    if name==CENTER:return dict(room=4,group=name,revision=0)
    x=next((x for x in p.discovery.catalog(db).values() if x["name"]==name),None)
    check(x and p.discovery.verified(x) and x["mode"]=="内部群" and not x["duty"],"内部群待重新核实")
    return dict(room=x["room"],group=name,revision=x["revision"])


def snapshot(db):
    return dict(group=group(db), rules=config(db),trial={k:v for k,v in session(db).items() if k!="checks"}, faultTypes=FAULTS,
        openCount=db.execute("SELECT COUNT(*) FROM fault232 WHERE state='待处理'").fetchone()[0],
        cases=cases(db),errors=[
        dict(r) for r in db.execute("""select n.event,n.reason,n.created,json_extract(j.data,'$.ref') ref
          from notice23 n join jobs j on j.id=n.parent where child is null order by n.rowid desc limit 12""")
    ])


def sample(vendor, rule, vendors, number):
    import parallel22 as m
    check(1 <= number, "试点编号不足")
    data = dict(m.example(), vendor=vendor)
    job=m.part(data,dict(rule,inherit=True),dict(m.BASE),vendors,number)
    return dict(job, origin="联调", priority=1, trial=True)


def event_job(job, kind, style, number, at):
    check(kind in EVENTS and (job["room"] in (1,2,3) or "supplier" in job) and job["kind"]=="进货")
    r=job["receipt"]
    from contract22 import notification
    # Use the same pack conversion as the supplier template even for legacy templates.
    lines=[]
    for item,rec in zip(job["items"],[r,*job.get("more",[])],strict=True):
        amount=notification(dict(job,items=[item],receipt=dict(rec,template=DEFAULT_TEMPLATE))).split("\n")[2].split("：",1)[1]
        lines.append((rec["title"],rec["color"],amount))
    title,color,amount=lines[0]
    if len(lines)>1:
        same=len({x[0] for x in lines})==1
        desc="、".join(("" if same else t)+c+a for t,c,a in lines)
        title=title if same else "合并："
        amount=lines[-1][2]
        color=desc[:-len(amount)]
        if len(title+desc)>29 or len(color)>20:
            title,color,amount="本次进货","共",str(len(lines))+"条"
    event=dict(type=kind,vendor=r["vendor"],title=title,color=color,
               amount=amount,warehouse=r["warehouse"],source=job["ref"],style=style,
               time=datetime.fromtimestamp(at,TZ).strftime("%H:%M"))
    out=dict(kind="内部通知",origin="内部",room=4,vendor=0,ref=str(number),event=event,
             priority=1,items=[],format="内部",trial=bool(job.get("trial")))
    out["text"]=render(out)
    return out


def append(db, job, batch, order, actor, until, now=None):
    if (job.get("room")==4 and not job.get("trial") and not job.get("manual")
        and (group(db)!=CENTER or p.cfg(db,"device",{}).get("ops31"))):
        job=dict(job,center31=target(db))
        job["text"]=render(job)
    key=p.secrets.token_hex(16)
    if now is None: now=p.clock()
    db.execute("""INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
                  VALUES(?,?,?,1,'queued',?,?,?,?,?)""",
        (key,batch,order,now,until,now,p.enc(dict(job,id=key,config=p.cfg(db,"revision",1))),actor))
    p.put(db,"seq",int(job["ref"]))
    p.log(db,key,"queued",actor)
    return key


def completed(db,parent):
    # One receipt for the batch, even when limits required multiple supplier cards.
    return list(db.execute("""SELECT * FROM jobs WHERE batch=? AND json_extract(data,'$.origin')='自动'
        AND json_extract(data,'$.kind')='进货' ORDER BY rowid""",(parent["batch"],)))


def summary(parts,style,number,at):
    check(parts and all(x["state"] in ("confirmed","verified") for x in parts),"整批通知尚未完成")
    jobs=[json.loads(x["data"]) for x in parts]
    out=event_job(jobs[0],"sent",style,number,at)
    if len(jobs)>1:
        vendors={j["vendor"] for j in jobs}
        stores={j["receipt"]["warehouse"] for j in jobs}
        e=out["event"]
        if len(vendors)>1:e["vendor"]="共"+str(len(vendors))+"家"
        if len(stores)>1:e["warehouse"]="共"+str(len(stores))+"个仓库"
        e.update(title="共"+str(sum(len(j["items"]) for j in jobs))+"项",color="，厂家通知",amount=str(len(jobs))+"条")
        out["text"]=render(out)
    return out


def emit(db, parent, kind):
    job=json.loads(parent["data"])
    if "receipt" not in job or job["kind"]!="进货" or (job["room"] not in (1,2,3) and "supplier" not in job):
        return
    if job.get("manual") or (job.get("trial") and (kind!="sent" or session(db).get("batch")!=parent["batch"])):
        return
    cfg=config(db)
    if not cfg.get(kind if kind in ("posted","sent") else "issue"):
        return
    parts=None
    if kind=="sent" and job.get("origin")=="自动" and job.get("batch29"):
        parts=completed(db,parent)
        if not parts or any(x["state"] not in ("confirmed","verified") for x in parts):return
        parent=parts[0]
    if db.execute("SELECT 1 FROM notice23 WHERE parent=? AND event=?",(parent["id"],kind)).fetchone():
        return
    now=p.clock()
    try:
        args=(cfg["style"],p.cfg(db,"seq",2200)+1,now)
        child=summary(parts,*args) if parts else event_job(job,kind,*args)
        key=append(db,child,parent["batch"],parent["ord"],0,
            parent["until"] if job.get("trial") else now+1800,now)
        reason=""
    except (KeyError,TypeError,ValueError,ArithmeticError):
        key=None
        reason="内部模板字段过长或数据不完整，未发送"
    db.execute("INSERT INTO notice23 VALUES(?,?,?,?,?)",(parent["id"],kind,key,reason,now))


def transition(db,row,state):
    if "duty" in json.loads(row["data"]):
        p.duty.transition(db,row,state)
        return
    after_state(db,row,state)
    if state in ("confirmed","verified"):
        emit(db,row,"sent")
    elif state in ("review","expired","unsent"):
        emit(db,row,"review" if state=="review" else "failed")
    tick(db)


def stop(db):
    active=session(db)
    if active:
        db.execute("""UPDATE jobs SET state='cancelled',reason='联调关闭',updated=?
                      WHERE batch=? AND state='queued'""",(p.clock(),active["batch"]))
        p.put(db,"pilot23",{})
        p.log(db,active["batch"],"trial-end")


def tick(db):
    active=session(db)
    if not active:
        return
    if active["until"]<=p.clock() or not db.execute(
        "SELECT 1 FROM jobs WHERE batch=? AND state IN ('queued','reserved','submitted')",
        (active["batch"],)).fetchone():
        stop(db)


def verify(db, row, task):
    if task.get("trial"):
        check(session(db).get("batch")==row["batch"],"联调已停止")
    if task.get("manual") or task.get("alert"):
        return verify_extra(db,row,task)
    if "supplier" in task:
        dest=p.parallel.destination(db,task["vendor"])
        check(task.get("origin")=="自动" and dest["room"]==task["room"] and
              task["supplier"]["group"]==dest["name"] and 0 < task["supplier"]["revision"]<=dest.get("revision"))
        return
    if task["room"]!=4:
        check("event" not in task and p.match(p.rooms(db),task["vendor"])["room"]==task["room"])
        if task.get("trial"):
            vendor=task["vendor"]
            rule=p.parallel.profiles(db)[str(vendor)]
            expected=sample(vendor,rule,{vendor:rule["name"]},int(task["ref"]))
            check(dict(expected,id=row["id"],config=task["config"])==task)
        return
    link=db.execute("""SELECT j.*,n.event FROM notice23 n JOIN jobs j ON n.parent=j.id
        WHERE n.child=?""",(row["id"],)).fetchone()
    check(link and link["batch"]==row["batch"],"内部通知缺少来源")
    kind=link["event"]
    check((kind=="sent" and link["state"] in ("confirmed","verified")) or
          (kind=="review" and link["state"]=="review") or
          (kind=="failed" and link["state"] in ("expired","unsent")) or
          (kind=="posted" and json.loads(link["data"]).get("origin")=="自动"),"原通知状态已改变")
    original=json.loads(link["data"])
    args=(config(db)["style"],int(task["ref"]),row["created"])
    expected=summary(completed(db,link),*args) if kind=="sent" and original.get("batch29") else event_job(original,kind,*args)
    if "center31" in task:
        expected.update(center31=target(db))
        expected["text"]=render(expected)
    check(dict(expected,id=row["id"],config=task["config"])==task,"内部模板已改变")


def admin(db,b,actor,vs):
    cfg=config(db)
    check(b["revision"]==cfg["revision"],"通知规则已变化，请刷新")
    if b["op"]=="center23":
        check(not session(db) and not db.execute("""SELECT 1 FROM jobs WHERE state IN
        ('queued','reserved','submitted') AND json_extract(data,'$.room')=4""").fetchone(),"请先处理在途内部通知")
        if "daily" in b:
            check(type(b["daily"]) is bool)
            p.put(db,"daily33",b["daily"])
        saved={k:b[k] for k in ("sent","posted","issue","style")}
        check(all(type(saved[k]) is bool for k in ("sent","posted","issue")))
        check(saved["style"] in ("厂家优先","商品优先"))
        if "group" in b and b["group"]!=group(db):
            name=b["group"]
            check(name==CENTER or (p.cfg(db,"device",{}).get("ops31") and
                  any(x["name"]==name and p.discovery.allowed(x) for x in p.discovery.catalog(db).values())),
                  "请选择 B 已确认的群聊，不能选择进货群")
            check(name==CENTER or not any(x.get("formal") and x["group"]==name for x in p.parallel.profiles(db).values()))
            p.put(db,"internalGroup31",name)
            p.put(db,"directory25",p.discovery.catalog(db))
            p.duty.tick(db)
        p.put(db,"center23",dict(saved,revision=cfg["revision"]+1))
        p.log(db,"center23","rules",actor)
        return {"ok":True}
    check(b["op"] in ("trialProof23","trial23") and cfg["sent"],"请先开启并保存发送成功提醒")
    v=b["vendor"]
    check(type(v) is int and v in vs)
    rule=p.parallel.profiles(db).get(str(v))
    check(rule and rule["mode"] in ("all","sales") and rule["name"]==vs[v],"请选择已开启进货的厂家")
    dest=p.match(p.rooms(db),v)
    check(dest["name"]==rule["group"] and dest["name"] in ROOMS)
    n=p.cfg(db,"seq",2200)+1
    job=sample(v,rule,vs,n)
    expected=event_job(job,"sent",cfg["style"],n+1,p.clock())
    token=p.digest([job,cfg,p.cfg(db,"revision",1),dest["name"]])
    if b["op"]=="trialProof23":
        return dict(token=token,room=dest["name"],supplier=job["text"],internal=expected["text"])
    check(b["token"]==token and not session(db),"预览过期或已执行")
    check(p.cfg(db,"paused") and not db.execute(
        "SELECT 1 FROM jobs WHERE state IN ('reserved','submitted','review')").fetchone(),"请先暂停普通队列并核实在途任务")
    dev=p.cfg(db,"device",{})
    check(dev.get("version")==p.VERSION and 0<=p.clock()-dev.get("at",0)<22,"B 模块未就绪")
    batch=p.secrets.token_hex(8)
    end=p.clock()+600
    append(db,job,batch,"联调"+str(n),actor,end)
    p.put(db,"pilot23",dict(batch=batch,until=end,room=dest["name"],ref=str(n)))
    p.log(db,batch,"trial-start",actor)
    return {"ok":True}


def recover_route_cases(db):
    # Backfill only explicit automatic route holds. Never enqueue or send an
    # alert on upgrade, and never reopen a case an operator already closed.
    if p.cfg(db,"routeCasesRecovered"):
        return
    for run in db.execute("""SELECT item,created,reason,detail FROM parallel_run
            WHERE mode='自动' AND job IS NULL AND reason='厂家群待核实'
            AND NOT EXISTS (SELECT 1 FROM joined29 WHERE item=parallel_run.item)"""):
        code="item-"+str(run["item"])
        if db.execute("""INSERT OR IGNORE INTO fault232(code,created,updated,reason,detail)
                VALUES(?,?,?,?,?)""",(code,run["created"],run["created"],run["reason"],run["detail"])).rowcount:
            p.log(db,code,"recover-route-case")
    p.put(db,"routeCasesRecovered",True)


def cases(db,offset=0):
    items=[]
    for r in db.execute("""SELECT f.*,j.state js,j.grant_at,j.until,j.data body,j.reason job_reason,a.state delivery,r.reason held
        FROM fault232 f LEFT JOIN jobs j ON j.id=f.job LEFT JOIN jobs a ON a.id=f.alert
        LEFT JOIN parallel_run r ON r.item=json_extract(f.detail,'$.id') AND f.code='item-'||r.item
        ORDER BY (f.state='待处理') DESC,f.updated DESC,f.rowid DESC LIMIT 100 OFFSET ?""",(offset,)):
        d=json.loads(r["detail"])
        retry=bool(d.get("id") and not d.get("demo") and r["state"]=="待处理"
            and r["code"].startswith(("item-","task-")) and (not r["job"] or
            (not r["grant_at"] and r["js"] in ("unsent","lookup_failed","expired","cancelled"))))
        if (r["reason"] == p.DRAFT_SKIPPED and r["state"] == "待处理" and r["js"] == "review"
                and not r["grant_at"] and r["until"] > p.clock() + 25 and "work_reminder" in json.loads(r["body"])):
            retry = True
        history=bool(r["state"]=="已处理" and r["job_reason"]=="已人工结单"
                     and d.get("id") and not r["grant_at"] and not d.get("demo"))
        reason=r["held"] if r["reason"]=="商品资料异常" and r["held"]=="厂家群待核实" else r["reason"]
        items.append(dict(id=r["code"],jobId=r["job"],history=history,problem=p.explain(reason),
            revision=r["revision"],created=r["created"],updated=r["updated"],reason=reason,
            state=r["state"],ref=d.get("ref") or d.get("doc",""),
            title=d.get("title",""),color=d.get("color",""),qty=str(d.get("qty",""))+d.get("unit",""),
            warehouse=d.get("warehouse",""),vendor=d.get("vendor",0),delivery=r["delivery"] or "",
            retry=retry,jobState=r["js"] or "",demo=bool(d.get("demo"))))
    return items


def job_detail(job):
    r=job.get("receipt",{})
    item=(job.get("items") or [["","",""]])[0]
    if "more" in job:
        return dict(id=None,ref=job["ref"],title="合并进货，请逐项核对",vendor=job["vendor"],
                    qty=str(len(job["items"])),unit="条",color="",warehouse=r["warehouse"],pack=0,demo=False)
    return dict(id=job.get("receipt_id"),ref=job["ref"],title=r.get("title",job["kind"]),
                vendor=job.get("vendor",0),qty=item[1],unit=item[2],color=r.get("color",""),
                warehouse=r.get("warehouse",""),pack=r.get("pack",0),demo=bool(job.get("trial")))


def alert_data(reason,d,demo):
    import parallel22 as m
    def safe(s,limit,default):
        try:return field(m.clean(s),limit)
        except (TypeError,ValueError):return default
    title=d.get("title","")
    qty=str(d.get("qty",""))
    if d.get("pack") and qty.isdigit() and int(qty)%d["pack"]==0:
        amount=str(int(qty)//d["pack"])+"件"
    else:
        amount=qty+d.get("unit","")
    product=safe(title+d.get("color","")+amount,23,"详见异常记录")
    detail="送至"+safe(d["warehouse"].removesuffix("仓库"),16,"待核仓库") if d.get("warehouse") else "请查看异常记录"
    # Keep the deployed worker's fixed alert categories. Show the actual
    # validation failure in the detail line and retain it verbatim in fault232.
    if reason not in FAULTS:
        detail=safe(reason,22,"请查看异常记录")
        reason="群配置变化" if "群" in reason else "商品资料异常"
    if reason=="设备恢复":
        product="通知服务已恢复"
        detail="积压"+str(min(d.get("count",0),99999))+"条，详见网站"
    return dict(reason=reason,product=product,detail=detail,demo=demo)


def card(reason,d,demo,n):
    job=dict(kind="异常提醒",origin="内部",room=4,vendor=0,ref=str(n),items=[],format="内部",
             priority=1,alert=alert_data(reason,d,demo))
    job["text"]=render(job)
    return job


def register(db,key,reason,d,job=None,alert=True):
    now=p.clock()
    if not db.execute("""INSERT OR IGNORE INTO fault232(code,created,updated,reason,detail,job)
                        VALUES(?,?,?,?,?,?)""",(key,now,now,reason,p.enc(d),job)).rowcount:
        return
    p.log(db,key,"fault-"+reason)
    n=p.cfg(db,"seq",2200)+1
    if alert and config(db)["issue"]:
        msg=card(reason,d,False,n)
        token=append(db,msg,p.secrets.token_hex(8),"异常"+str(n),0,now+1800,now)
        db.execute("UPDATE fault232 SET alert=? WHERE code=?",(token,key))


def inspect_receipt(db,row,vs,routes):
    floor=p.cfg(db,"faultFloor232")
    if not floor or row["id"]<=floor["floor"] or row["ts"]<floor["since"] or p.clock()-row["ts"]>=1800:
        return
    vendor=row["vendor"]
    route=routes.get(str(vendor))
    if route and (route["mode"] in ("observe","off") or row["ts"]<route["since"] or
                  row["id"]<=route["floor"] or (route["mode"]=="sales" and row["origin"]!="开单补货")):
        return
    if db.execute("SELECT 1 FROM parallel_run WHERE item=?",(row["id"],)).fetchone():return
    if not vendor or vendor not in vs:
        reason="未找到厂家"
    elif "厂家" in row.get("issue",""):
        reason="厂家归属冲突"
    elif not route:
        reason="厂家未绑定群"
    elif row["issue"]:
        reason="商品资料异常"
    else:
        return
    register(db,"item-"+str(row["id"]),reason,row)


def check_connection(db):
    last=p.cfg(db,"device",{}).get("at")
    if last and p.clock()-last>90 and not p.cfg(db,"lost232"):
        p.put(db,"lost232",last)
        register(db,"connection-"+str(last),"设备离线",{"title":"B 心跳中断"},alert=False)


def recovered(db):
    last=p.cfg(db,"lost232")
    if last:
        key="connection-"+str(last)
        db.execute("UPDATE fault232 SET state='已恢复',revision=revision+1,updated=? WHERE code=? AND state='待处理'",(p.clock(),key))
        count=db.execute("SELECT COUNT(*) FROM jobs WHERE state='queued' AND COALESCE(json_extract(data,'$.trial'),0)=0").fetchone()[0]
        register(db,"restored-"+str(last),"设备恢复",{"title":"待发"+str(count)+"条","count":count},alert=count>0)
        db.execute("UPDATE fault232 SET state='已恢复' WHERE code=? AND alert IS NULL",("restored-"+str(last),))
        p.put(db,"lost232",0)


def after_state(db,row,state):
    task=json.loads(row["data"])
    if state in ("review","unsent","expired","lookup_failed"):
        reason={"review":"发送待核对","unsent":"确认未发送","expired":"通知已过期"}.get(state)
        if not reason:
            reason=db.execute("SELECT reason FROM jobs WHERE id=?",(row["id"],)).fetchone()[0]
        detail = job_detail(task)
        if state == "review" and db.execute("SELECT reason FROM jobs WHERE id=?", (row["id"],)).fetchone()[0] == p.DRAFT_SKIPPED:
            reason = p.DRAFT_SKIPPED
            group = next((task[k]["group"] for k in ("work_reminder", "channel_reply", "supplier", "center31")
                          if k in task), None)
            group = group or (TARGETS[task["room"]-1] if 1 <= task["room"] <= len(TARGETS) else str(task["room"]))
            detail.update(title=group + " · " + task["text"].splitlines()[0][:80], group=group)
        register(db,"task-"+row["id"],reason,detail,job=row["id"],
                 alert=state=="lookup_failed" and task["room"]!=4 and not task.get("trial")
                 and not p.assurance.lookup_alert(task))
        if task.get("trial") and session(db).get("batch")==row["batch"]:
            stop(db)
    if state=="unsent":
        db.execute("UPDATE fault232 SET reason='确认未发送',updated=?,revision=revision+1 WHERE job=? AND state='待处理'",(p.clock(),row["id"]))
    if state in ("confirmed","verified"):
        db.execute("UPDATE fault232 SET state='已处理',updated=?,revision=revision+1 WHERE job=? AND state='待处理'",(p.clock(),row["id"]))


def verify_extra(db,row,task):
    if task.get("manual"):
        check(task.get("trial") and task["room"] in range(1,5))
        check(task["kind"]=="群定位" or task["room"]==4 or p.match(p.rooms(db),task["vendor"])["room"]==task["room"])
        check(session(db).get("checks",{}).get(row["id"])==p.digest(task),"联调计划已过期")
        return
    check(task["room"]==4 and not task["alert"]["demo"])
    case=db.execute("SELECT * FROM fault232 WHERE alert=?",(row["id"],)).fetchone()
    check(case and case["state"]=="待处理" and config(db)["issue"],"异常已处理或规则关闭")
    check(alert_data(case["reason"],json.loads(case["detail"]),False)==task["alert"])


def plan_manual(db,b,vs):
    import parallel22 as m
    kind=b["mode"]
    n=p.cfg(db,"seq",2200)+1
    count,gap=b["count"],b["gap"]
    check(type(count) is int and 1<=count<=5 and type(gap) is int and 30<=gap<=180,"次数 1 至 5，间隔 30 至 180 秒")
    check(kind in ("search","custom","internal","fault"))
    room=b["room"]
    check(type(room) is int and 1<=room<=4)
    planned=[]
    for seq in range(n,n+count):
        if kind=="search":
            task=dict(kind="群定位",room=room,vendor=0,items=[],ref=str(seq),format="定位")
        elif kind=="fault":
            check(room==4 and b["reason"] in FAULTS)
            task=card(b["reason"],m.example(),True,seq)
        elif kind=="internal":
            check(room==4)
            example=m.part(m.example(),dict(group=ROOMS[0],inherit=True,name="模拟厂家"),m.BASE,{-1:"模拟厂家"},"0000")
            task=event_job(example,"sent",config(db)["style"],seq,0)
        else:
            v=b["vendor"]
            check(type(v) is int and v in vs and room<=3)
            group=p.match(p.rooms(db),v)
            route=m.profiles(db).get(str(v))
            check(route and route["mode"] in ("sales","all") and group["room"]==room and route["group"]==group["name"],"请选择已开启、绑定正确的厂家")
            note=field(b.get("note",""),8,True)
            line=dict(m.example(),title=field(b["title"],16),color=field(b["color"],10),
                     qty=b["qty"],unit=b["unit"],pack=0,warehouse=field(b["warehouse"],10),vendor=v)
            template=DEFAULT_TEMPLATE+("，{进货备注}" if note else "")
            task=m.part(line,dict(route,inherit=True),dict(m.BASE,template=template,note=note),vs,seq)
        task.update(manual=kind,trial=True,origin="手动测试",gap=gap,priority=1)
        task["text"]=render(task)
        planned.append(task)
    return planned


def run_manual(db,b,vs,actor):
    planned=plan_manual(db,b,vs)
    token=p.digest([planned,p.cfg(db,"revision",1),config(db),p.cfg(db,"paused",False)])
    if b["op"]=="manualPreview":
        return dict(token=token,parts=[dict(text=t["text"],room=t["room"],ref=t["ref"]) for t in planned])
    check(b["token"]==token and not session(db),"预览已过期或已有测试正在执行")
    check(p.cfg(db,"paused"),"请先暂停普通队列")
    check(not db.execute("SELECT 1 FROM jobs WHERE state IN ('reserved','submitted','review')").fetchone(),"请先核实在途或未回读的任务")
    dev=p.cfg(db,"device",{})
    check(dev.get("version")==p.VERSION and 0<=p.clock()-dev.get("at",0)<22,"B 模块未就绪")
    batch=p.secrets.token_hex(8)
    end=p.clock()+600+(len(planned)-1)*b["gap"]
    checks={}
    for t in planned:
        key=append(db,t,batch,"手测"+t["ref"],actor,end)
        checks[key]=p.digest(dict(t,id=key,config=p.cfg(db,"revision",1)))
        if t["manual"]=="fault":
            register(db,"demo-"+key,t["alert"]["reason"],dict(job_detail(t),title=t["alert"]["product"],warehouse="百鑫"),alert=False)
            db.execute("UPDATE fault232 SET alert=? WHERE code=?",(key,"demo-"+key))
    first=planned[0]
    p.put(db,"pilot23",dict(batch=batch,until=end,room=TARGETS[first["room"]-1],ref=first["ref"],
          checks=checks,count=len(planned),manual=b["mode"],gap=b["gap"]))
    p.log(db,batch,"manual-start",actor)
    return {"ok":True,"count":len(planned)}


def close_case(db,r,state,actor):
    check(state in ("已处理","已忽略","已重新提交"))
    p.alerts.close(db, r["job"], p.clock())
    if r["alert"]:
        alert=db.execute("SELECT * FROM jobs WHERE id=?",(r["alert"],)).fetchone()
        check(not alert or alert["state"] not in ("reserved","submitted"),"正在发送提醒，请稍后处理")
        if alert and alert["state"]=="queued":
            db.execute("UPDATE jobs SET state='cancelled',reason='异常已处理',updated=? WHERE id=?",(p.clock(),r["alert"]))
            tick(db)
    db.execute("UPDATE fault232 SET state=?,revision=revision+1,updated=?,actor=? WHERE code=?",(state,p.clock(),actor,r["code"]))
    p.log(db,r["code"],state,actor)


def handle(path,tr,b,actor):
    import parallel22 as m
    op=b["op"]
    if op in ("manualPreview","manualStart"):
        vs=p.suppliers(tr) if b["mode"]=="custom" else {}
        with p.store(path) as db:return run_manual(db,b,vs,actor)
    item_snapshot = None
    if op in ("casePreview", "caseRetry"):
        with p.store(path) as db:
            info = db.execute("SELECT detail FROM fault232 WHERE code=? AND revision=?",
                              (b["id"], b["revision"])).fetchone()
            if info and b["id"].startswith(("item-", "task-")):
                item_snapshot = json.loads(info["detail"]).get("id")
        if item_snapshot:
            vs = p.suppliers(tr)
            rows = m.read(tr, ids=[item_snapshot])
    with p.store(path) as db:
        if op=="caseList":
            offset=b.get("offset",0)
            check(type(offset) is int and 0<=offset<=1000000)
            return dict(rows=cases(db,offset))
        r=db.execute("SELECT * FROM fault232 WHERE code=?",(b["id"],)).fetchone()
        history = op in ("casePreview","caseRetry") and b.get("history") is True
        check(r and r["state"]==("已处理" if history else "待处理")
              and r["revision"]==b["revision"],"记录已更新")
        old=db.execute("SELECT * FROM jobs WHERE id=?",(r["job"],)).fetchone()
        if history:
            check(old and old["reason"]=="已人工结单" and old["state"]=="cancelled","仅可重新提交已结单的未发通知")
        if op=="caseAction":
            check(b["state"] in ("已忽略","已处理"))
            check(not old or old["state"]!="review","先在通知记录核实发送结果")
            close_case(db,r,b["state"],actor)
            return dict(ok=True)
        if old and r["reason"] == p.DRAFT_SKIPPED and "work_reminder" in json.loads(old["data"]):
            task = json.loads(old["data"])
            now = p.clock()
            check(old["state"] == "review" and not old["grant_at"] and old["until"] > now + 25,
                  "提醒已过期或已有提交记录")
            check(not session(db) and not p.cfg(db, "paused", False), "请先恢复普通队列")
            p.check_binding(db, task)
            p.reminder_module(task).verify(db, old, task)
            token = p.digest([task, r["code"], r["revision"]])
            if op == "casePreview":
                return dict(token=token, parts=[task])
            check(op == "caseRetry" and token == b.get("token"), "请重新预览提醒")
            close_case(db, r, "已重新提交", actor)
            p.transition(db, old, "cancelled", "已重新提交")
            key = p.secrets.token_hex(16)
            db.execute("""INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
                          VALUES(?,?,?,1,'queued',?,?,?,?,?)""",
                       (key, p.secrets.token_hex(8), old["ord"], now, old["until"], now,
                        p.enc(dict(task, id=key)), actor))
            table = {p.bag_reminder: "bag_reminder_runs", p.reminder: "work_reminder_runs",
                     p.qianniu_print: "qianniu_print_runs"}[p.reminder_module(task)]
            db.execute(f"""UPDATE {table} SET job_id=?,status='queued',error='',updated_at=?
                          WHERE job_id=?""", (key, now, old["id"]))
            db.execute("INSERT INTO resend VALUES(?,?,?,?,?,?,?,?)",
                       (key, None, old["id"], r["code"], None, "{}", actor, now))
            p.log(db, key, "resend-" + r["code"], actor)
            return dict(ok=True, job=key)
        data=json.loads(r["detail"])
        check(r["code"].startswith(("item-","task-")) and data.get("id") and not data.get("demo"),"请先在进货对照中确认原记录")
        check(not old or old["reason"] != "已人工发送", "已人工发送")
        check(not old or (old["grant_at"]==0 and old["state"] in ("expired","lookup_failed","unsent","cancelled")),"有提交记录或结果待核对，不允许重新触发")
        item=data["id"]
        check(item_snapshot and item_snapshot == item, "记录已更新")
        check(len(rows)==1 and rows[0]["id"]==item,"入库已撤销或明细不存在")
        row=rows[0]
        run=db.execute("SELECT * FROM parallel_run WHERE item=?",(item,)).fetchone()
        check(not run or run["job"]==r["job"],"原明细已经处理，请勿重复发送")
        check(not r["job"] or old,"原任务不存在，请人工核对")
        check(not db.execute("SELECT 1 FROM joined29 WHERE item=?",(item,)).fetchone(),
              "该明细已合并发送，请核对原任务")
        # Also detect orphaned tasks, including secondary lines in merged cards.
        conflict=db.execute("""SELECT 1 FROM jobs j
            WHERE (grant_at>0 OR state NOT IN ('expired','lookup_failed','unsent','cancelled')
                   OR reason='已人工发送')
            AND (json_extract(data,'$.receipt_id')=? OR EXISTS
                 (SELECT 1 FROM json_each(j.data,'$.receipt_ids') WHERE value=?)) LIMIT 1""",
            (item,item)).fetchone()
        check(not conflict,"该明细已发送、在途或结果待核对，不能重复发送")
        check(row["vendor"] and row["vendor"] in vs,"未找到有效厂家，请先补充厂家")
        route=m.profiles(db).get(str(row["vendor"]))
        check(route,"该厂家尚未配置进货群")
        check(not route.get("pending"),"厂家群待核实")
        check(route["mode"]=="all" or (route["mode"]=="sales" and row["origin"]=="开单补货"),
              "厂家群未启用或该进货不在发送范围")
        formal=bool(route.get("formal"))
        mode="自动" if formal else "回放"
        job=m.make(db,row,vs,p.cfg(db,"seq",2200)+1,mode,approved=formal)
        token=p.digest([job,r["code"],r["revision"]])
        if op=="casePreview":return dict(token=token,parts=[job])
        check(op=="caseRetry" and token==b.get("token"),"进货明细、群配置或编号已变化，请重新预览")
        check(not session(db) and not p.cfg(db,"paused",False),"请先结束联调并恢复队列后重新预览")
        batch=p.secrets.token_hex(8)
        close_case(db,r,"已重新提交",actor)
        now=p.clock()
        key=append(db,job,batch,row["doc"],actor,now+1800)
        db.execute("""INSERT INTO parallel_run(item,job,detail,mode,created,reason) VALUES(?,?,?,?,?,'')
            ON CONFLICT(item) DO UPDATE SET job=excluded.job,detail=excluded.detail,mode=excluded.mode,
            created=excluded.created,reason=''""",(item,key,p.enc(row),mode,now))
        db.execute("UPDATE fault232 SET job=? WHERE code=?",(key,r["code"]))
        db.execute("INSERT INTO resend VALUES(?,?,?,?,?,?,?,?)",
                   (key,item,r["job"],r["code"],row["ts"],p.enc(m.profiles(db)[str(row["vendor"])]),actor,now))
        p.log(db,key,"resend-"+r["code"],actor)
        if formal:
            emit(db,db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone(),"posted")
        return dict(ok=True,job=key)
