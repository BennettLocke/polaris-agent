"""Receipt comparison and opt-in shadow delivery. ERP connections are read-only."""

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import os

import purchase as p
from contract22 import DEFAULT_TEMPLATE, FIELDS, ROOMS, TARGETS, group_name, check, field, pattern, render

OTHER_ENTER_PATTERN = r"^IN[0-9]{17}(-[0-9a-f]{12})?$"
TZ = timezone(timedelta(hours=8))
BASE = {"template": DEFAULT_TEMPLATE, "arrival": "", "note": ""}
MARKS = (
    "正确",
    "数量错误",
    "商品或颜色错误",
    "供应商错误",
    "仓库错误",
    "遗漏",
    "重复",
    "其他",
    "未核对",
)


def receipt_sql(q):
    # Probe on the same connection, without reading any document values.
    columns = q("SELECT * FROM stock_document LIMIT 0").description
    has_gift = any(col[0].lower() == "gift_request_id" for col in columns)
    gift_column = "d.gift_request_id," if has_gift else ""
    gift_filter = "AND d.gift_request_id IS NULL" if has_gift else ""
    return f"""SELECT i.id,d.doc_type,d.doc_no AS doc,{gift_column}UNIX_TIMESTAMP(d.confirmed_at) AS ts,
    IF(d.note LIKE '开单前自动补货%%','开单补货','单独进货') AS origin,
    d.related_party_id AS party,i.sku_id,i.sku_no_snapshot AS code,i.title_snapshot AS title,
    i.quantity AS qty,u.name AS unit,w.name AS warehouse,s.sku_no AS sku,s.color,
    s.default_supplier_id AS sv,s.unit_id=i.unit_id AS same_unit,
    s.status='active' AND s.deleted_at IS NULL AND a.status='active' AND a.deleted_at IS NULL AS usable,
    a.id AS spu,a.default_supplier_id AS pv,a.product_type,a.series,a.title AS current_title,
    s.purchase_policy='one_case' OR a.purchase_policy='one_case' AS bycase,
    a.case_pack_qty AS pack,r.color AS saved_color,r.case_pack AS saved_pack,r.supplier_id AS posted,
    r.state AS state
    FROM stock_document_item i JOIN stock_document d ON d.id=i.stock_document_id
    LEFT JOIN product_sku s ON s.id=i.sku_id LEFT JOIN product_spu a ON a.id=s.spu_id
    LEFT JOIN product_unit u ON u.id=i.unit_id AND u.is_enabled=1
    LEFT JOIN warehouse w ON w.id=d.warehouse_id AND w.is_enabled=1
    LEFT JOIN supplier_receipt r ON r.item_id=i.id
    WHERE d.direction='in' AND d.status='confirmed' AND d.confirmed_at IS NOT NULL
    AND COALESCE(d.doc_no, '') NOT LIKE 'GP-%%' {gift_filter}
    AND d.canceled_at IS NULL AND i.quantity>0 AND (d.doc_type='purchase_in'
    OR (d.doc_type='other_enter' AND d.doc_no REGEXP ?)) """


def is_gift_purchase(row):
    for key in row.keys():
        name = key.lower()
        if name == "gift_request_id" and row[key] is not None:
            return True
        if name in ("doc", "doc_no") and str(row[key]).upper().startswith("GP-"):
            return True
    return False


def watermark(transaction):
    with transaction() as q:
        q("START TRANSACTION READ ONLY")
        return int(q("SELECT COALESCE(MAX(id),0) AS n FROM stock_document_item").fetchone()["n"])


def series(x):
    if x["product_type"] == "gift_box":
        m = re.match(r"^\s*【([^】]+)】", x.get("current_title") or x.get("title") or "")
        key = (m[1] if m else x["series"] or "").strip()
        if key:
            return "gift:" + key
    return "spu:" + str(x["spu"])


def resolve(row, bindings, defaults):
    key = series(row)
    options = defaults.get(key, set())
    principal = bindings.get(key) or (next(iter(options)) if len(options) == 1 else None)
    ids = {int(v) for v in (principal, row["sv"], row["posted"], row["party"]) if v}
    vendor = row["posted"] or principal or row["sv"] or row["party"] or 0
    issue = ""
    if (
        len(ids) != 1
        or (not bindings.get(key) and len(options) > 1)
        or not (principal or row["posted"] or row["sv"])
    ):
        issue = "厂家归属有冲突或缺失"
    if not (
        row["usable"]
        and row["code"] == row["sku"]
        and row["same_unit"]
        and row["unit"]
        and row["warehouse"]
        and row["product_type"] not in ("service", "shipping")
    ):
        issue = "商品、单位或仓库需核实"
    if row["state"] not in (None, "posted", "pending") or (
        row["saved_color"] and row["saved_color"] != row["color"]
    ):
        issue = "账单状态或颜色有变化"
    qty = Decimal(row["qty"])
    size = Decimal(row["saved_pack"] or row["pack"] or 0)
    pack = 0
    if row["bycase"] and size > 1 and size == int(size) and qty % size == 0:
        pack = int(size)
    return dict(
        id=int(row["id"]),
        doc=row["doc"],
        ts=int(row["ts"]),
        origin=row["origin"],
        vendor=int(vendor),
        code=row["code"],
        title=row["title"] or "",
        color=row["saved_color"] or row["color"] or "默认颜色",
        qty=format(qty.normalize(), "f"),
        unit=row["unit"] or "",
        warehouse=row["warehouse"] or "",
        pack=pack,
        issue=issue,
    )


def read(transaction, *, ids=None, floor=None, period=None):
    args = []
    if period is not None:
        # A second index over the confirmation date catches commits behind the ID cursor.
        start, end = period
        check(0 < end-start <= 86400)
        suffix = (" AND d.confirmed_at>=FROM_UNIXTIME(?) AND d.confirmed_at<FROM_UNIXTIME(?)"
                  " ORDER BY i.id LIMIT 10001")
        args = [start, end]
    elif ids is not None:
        check(1 <= len(ids) <= 40 and all(type(x) is int for x in ids))
        suffix = " AND i.id IN (" + ",".join("?" for _ in ids) + ")"
        args = list(ids)
    elif floor is not None:
        suffix = " AND i.id>? ORDER BY i.id ASC LIMIT 400"
        args = [floor]
    else:
        suffix = " AND d.confirmed_at>=DATE_SUB(NOW(),INTERVAL 30 DAY) ORDER BY i.id DESC LIMIT 500"
    with transaction() as q:
        q("START TRANSACTION READ ONLY")
        # console.transaction converts every '?' to '%s', including inside SQL literals.
        rows = q(receipt_sql(q) + suffix, OTHER_ENTER_PATTERN, *args).fetchall()
        if not rows:
            return []
        check(period is None or len(rows)<=10000,"当日明细过多，请人工核实")
        bindings = {
            x["series_key"]: x["supplier_id"]
            for x in q("SELECT series_key,supplier_id FROM supplier_series").fetchall()
        }
        defaults = {}
        for a in q("""SELECT id AS spu,title,product_type,series,default_supplier_id AS vendor
            FROM product_spu WHERE deleted_at IS NULL AND default_supplier_id IS NOT NULL AND product_type NOT IN ('service','shipping')""").fetchall():
            if a["vendor"]:
                defaults.setdefault(series(a), set()).add(a["vendor"])
    # MySQL REGEXP may ignore case under the column's collation.
    return [
        resolve(x, bindings, defaults)
        for x in rows
        if not is_gift_purchase(x)
        and (x["doc_type"].lower() != "other_enter" or re.fullmatch(OTHER_ENTER_PATTERN, x["doc"]))
    ]


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS parallel_run (
       item INTEGER PRIMARY KEY, created INTEGER NOT NULL, mode TEXT NOT NULL,
       detail TEXT NOT NULL, job TEXT UNIQUE, reason TEXT NOT NULL, mark TEXT NOT NULL DEFAULT '未核对',
       marked INTEGER, reviewer INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS resend(
        job TEXT PRIMARY KEY, item INTEGER, previous TEXT, code TEXT, receipt_at INTEGER,
        policy TEXT, actor INTEGER, created INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS resend_previous ON resend(previous)")
    # Keep the existing UNIQUE job invariant. Secondary lines point at the same job here.
    db.execute("CREATE TABLE IF NOT EXISTS joined29(item INTEGER PRIMARY KEY, job TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS run_time ON parallel_run(created)")
    db.execute("""CREATE TABLE IF NOT EXISTS templates22(
       revision INTEGER PRIMARY KEY, target INTEGER, created INTEGER, actor INTEGER, body TEXT)""")


def profiles(db):
    return p.cfg(db, "routes22", {})


def requested(db):
    return {v["group"]:v["pending"] for v in profiles(db).values() if v.get("formal") and v.get("pending")}


def check_supplier_change(db):
    # All supplier editors share a revision. Independent reminders have their
    # own target/revision checks and must not block changes to supplier routes.
    if p.cfg(db, "groupRevision") is None:
        p.put(db, "groupRevision", p.cfg(db, "revision", 1))
    check(not p.center.session(db) and not db.execute("""SELECT 1 FROM jobs
        WHERE state IN ('reserved','submitted','queued')
          AND json_type(data,'$.work_reminder') IS NULL
          AND json_type(data,'$.channel_reply') IS NULL
          AND json_type(data,'$.qianniu') IS NULL LIMIT 1""").fetchone(),
          "有通知在途，请待完成后保存")


def bind(db, b, vs, user):
    # A legacy future name is a memo. Only this explicit operation can create a real route.
    routes=profiles(db)
    v=b["vendor"]
    base=p.cfg(db,"revision",1)
    check(set(b)=={"op","base","vendor","group"} and b["base"]==base,"配置已变化，请刷新")
    check(type(v) is int and v>0 and type(b["group"]) is str)
    key=str(v)
    old=routes.get(key,{})
    name=b["group"].strip()
    if name:
        check(v in vs,"厂家已停用或更名")
        check(name!=p.center.group(db),"内部通知群不能用于进货")
        check(name not in (p.reminder.formal_groups(db) | p.bag_reminder.formal_groups(db)),"该群已绑定工作提醒，不能同时作为进货群")
        check(group_name(name) and name not in TARGETS,"请填完整厂家群名，限 2 至 24 个常用中英文、数字及标点，不能填测试群或通知中心")
        if old.get("formal") and old["group"]==name and old["name"]==vs[v]:
            return dict(ok=True,base=base,pending=bool(old.get("pending")))
        check(not any(k!=key and x.get("formal") and x["group"]==name for k,x in routes.items()),"该群已绑定其他厂家，请先核对")
        rule=dict(BASE,group=name,formal=True,pending=p.secrets.token_hex(8),mode="off",
                  name=vs[v],inherit=False,future=old.get("future",""),since=p.clock(),floor=0)
        routes[key]=rule
    else:
        check(old.get("formal"),"没有正式绑定")
        del routes[key]
    check_supplier_change(db)
    groups=p.rooms(db)
    for g in groups:
        if v in g["vendors"]:g["vendors"].remove(v)
    p.put(db,"rooms",groups)
    p.put(db,"routes22",routes)
    p.put(db,"revision",base+1)
    p.put(db,"directory25",p.discovery.catalog(db))
    p.duty.tick(db)
    p.log(db,key,"bind30" if name else "unbind30",user)
    return dict(ok=True,base=base+1,pending=bool(name))


def manage31(db,b,vs,user,upper):
    """Keep legacy routes in place until an explicit replacement. No historic replay."""
    base=p.cfg(db,"revision",1)
    check(b["base"]==base,"配置已变化，请刷新后再保存")
    check_supplier_change(db)
    v=b["vendor"]
    check(type(v) is int and (v==0 or v in vs),"请选择有效厂家")
    check(type(b["note"]) is str and type(b["arrival"]) is str)
    note,arrival=b["note"].strip(),b["arrival"].strip()
    recipe=template(dict(template=DEFAULT_TEMPLATE+("，{进货备注}" if note else "")+
                         ("，{到货时间}" if arrival else ""),note=note,arrival=arrival))
    check(len(note)+len(arrival)+bool(note)+bool(arrival)<=10,"备注及到货时间合计过长，请精简至 8 字以内")
    if not v:
        saved=recipe
        p.put(db,"default22",recipe)
    else:
        check(type(b["inherit"]) is bool and type(b["enabled"]) is bool and type(b["group"]) is str)
        g=b["group"].strip()
        key=str(v)
        old=profiles(db).get(key,{})
        check(g,"请填写企业微信群全名")
        check(old.get("name",vs[v])==vs[v] or old.get("group")!=g,"厂家名称已变化，请核对后改绑")
        if g!=old.get("group"):
            bind(db,dict(op="bind30",vendor=v,group=g,base=base),vs,user)
        routes=profiles(db)
        saved=routes[key]
        saved.update(recipe,inherit=b["inherit"])
        if saved.get("pending"):
            saved["enableOnProof"]=b["enabled"]
        else:
            on=saved["mode"] in ("all","sales")
            if b["enabled"]!=on:
                if b["enabled"]:
                    if not saved.get("formal"):
                        check(p.match(p.rooms(db),v)["name"]==g,"原群不可用，请改绑")
                    saved.update(mode=saved.pop("resumeMode","all"),floor=upper,since=p.clock())
                else:
                    saved.update(mode="off",resumeMode=saved["mode"])
        if saved["inherit"]:
            check(p.cfg(db,"default22",BASE)["template"].startswith(DEFAULT_TEMPLATE),"请先保存通用四行模板")
        p.put(db,"routes22",routes)
    p.put(db,"revision",base+1)
    db.execute("INSERT INTO templates22 VALUES(?,?,?,?,?)",(base+1,v,p.clock(),user,p.enc(saved)))
    p.log(db,str(v),"supplier31",user)
    return dict(ok=True,pending=bool(saved.get("pending")))


def activate(db, proofs, upper):
    if not proofs or not p.cfg(db,"device",{}).get("supplier30"):return
    routes=profiles(db)
    rows=p.discovery.catalog(db)
    for key,rule in routes.items():
        if not rule.get("pending") or proofs.get(rule["group"])!=rule["pending"]:continue
        dest=next((x for x in rows.values() if x["name"]==rule["group"] and p.discovery.verified(x)),None)
        if not dest or dest["mode"]!="进货群":continue
        # Exclude the entire pre-confirmation ERP history, including the search interval.
        check(type(upper) is int, "请重新确认厂家群")
        rule.update(mode="all" if rule.pop("enableOnProof",True) else "off",floor=upper,since=p.clock(),room=dest["room"],revision=dest["revision"])
        rule.pop("pending")
        p.put(db,"cursor22",min(upper,p.cfg(db,"cursor22",upper)))
        p.put(db,"routes22",routes)
        p.log(db,key,"verified30",0)


def same_target(profile, x):
    return (profile.get("formal") and not profile.get("pending") and x
            and x["room"]==profile.get("room") and x["name"]==profile["group"]
            and p.discovery.verified(x) and x["mode"]=="进货群" and not x["duty"]
            and 0 < profile.get("revision",0) <= x["revision"])


def align_routes(db, directory):
    routes=profiles(db)
    changed=False
    for key,rule in routes.items():
        x=directory.get(str(rule.get("room")))
        if same_target(rule,x) and rule["revision"]!=x["revision"]:
            rule["revision"]=x["revision"]
            changed=True
            p.log(db,key,"supplier-directory-sync")
    if changed:
        # Directory metadata only. Keep the binding window and config generation.
        p.put(db,"routes22",routes)


def destination(db, v):
    profile=profiles(db).get(str(v))
    check(profile,"该厂家尚未配置进货群")
    if not profile.get("formal"):return p.match(p.rooms(db),v)
    directory=p.discovery.catalog(db)
    x=directory.get(str(profile.get("room")))
    check(profile["mode"]=="all" and same_target(profile,x),"厂家群待核实")
    if x["revision"]!=profile["revision"]:
        align_routes(db,directory)
    return dict(x,priority=1)


def info(db):
    align_routes(db,p.discovery.catalog(db))
    return dict(
        routes=profiles(db),
        default=p.cfg(db, "default22", BASE),
        fields=FIELDS,
        history=[
            dict(dict(x), body=json.loads(x["body"]))
            for x in db.execute("SELECT * FROM templates22 ORDER BY revision DESC LIMIT 50")
        ],
        pulse=p.cfg(db, "scan22", {}),
        marks=MARKS,
    )


def template(body):
    t = {k: body[k] for k in BASE}
    if isinstance(t["template"], str):
        t["template"] = t["template"].replace("\r\n", "\n")
    pattern(t["template"])
    field(t["note"], 10, True)
    field(t["arrival"], 10, True)
    for var, k in (("进货备注", "note"), ("到货时间", "arrival")):
        check("{" + var + "}" not in t["template"] or t[k], "请填写" + var)
    return t


def clean(x):
    return re.sub(r"[\s【】]", "", x).replace("(", "（").replace(")", "）")


def part(row, profile, default, vs, ref):
    check(not row["issue"], row["issue"])
    vendor = row["vendor"]
    check(vendor in vs and vs[vendor] == profile["name"], "厂家不存在、停用或已更名")
    formal=profile.get("formal") is True
    check(formal or profile["group"] in ROOMS, "测试群尚未绑定")
    receipt = dict(
        title=clean(row["title"]),
        color=clean(row["color"]),
        warehouse=clean(row["warehouse"]).removesuffix("仓库"),
        vendor=clean(vs[vendor]),
        pack=row["pack"],
        **(default if profile["inherit"] else template(profile)),
    )
    job = dict(
        vendor=vendor,
        room=profile["room"] if formal else ROOMS.index(profile["group"]) + 1,
        kind="进货",
        ref=str(ref),
        format="简短",
        items=[[row["code"], row["qty"], row["unit"]]],
        receipt=receipt,
    )
    if formal:
        job["supplier"]=dict(group=profile["group"],revision=profile["revision"])
    job["text"] = render(job)
    return job


def example():
    return dict(
        title="【刻度】半斤",
        color="红色",
        warehouse="百鑫仓库",
        pack=20,
        code="SJ1098",
        qty="60",
        unit="套",
        issue="",
        vendor=-1,
    )


def setting(db, b, vs, user, upper):
    base = p.cfg(db, "revision", 1)
    check(b["base"] == base, "配置已更新，请刷新再保存")
    routes = profiles(db)
    v = b["vendor"]
    check(type(v) is int and (v == 0 or v in vs))
    saved = template(b)
    old = routes.get(str(v), {})
    default = p.cfg(db, "default22", BASE)
    if v:
        check(not old.get("formal"),"请先解除正式绑定再设置测试群")
        check(b["group"] in ROOMS and type(b["inherit"]) is bool, "只能填写三个测试群的完整群名")
        check(b["mode"] in ("off", "all", "sales", "observe"))
        check(isinstance(b.get("future", ""), str) and len(b.get("future", "")) <= 60)
        saved.update(
            group=b["group"],
            mode=b["mode"],
            name=vs[v],
            inherit=b["inherit"],
            future=b.get("future", "").strip(),
        )
        test = part(dict(example(), vendor=v), saved, default, vs, "0000")
    else:
        test = part(
            example(),
            dict(name="示例厂家", group=ROOMS[1], inherit=True),
            saved,
            {-1: "示例厂家"},
            "0000",
        )
    if b["op"] == "proof":
        return dict(text=test["text"])
    check_supplier_change(db)
    if v:
        groups = p.rooms(db)
        dest = groups[ROOMS.index(saved["group"])]
        check(
            (dest["enabled"] and dest["role"] != "只读") or saved["mode"] == "off",
            "目标群已停用或只读",
        )
        for room in groups:
            if v in room["vendors"]:
                room["vendors"].remove(v)
        dest["vendors"].append(v)
        same = all(old.get(k) == saved[k] for k in ("mode", "group", "name"))
        saved.update(
            floor=old["floor"] if same else upper, since=old["since"] if same else p.clock()
        )
        routes[str(v)] = saved
        p.put(db, "rooms", groups)
        p.put(db, "routes22", routes)
        if not same:
            p.put(db, "cursor22", min(upper, p.cfg(db, "cursor22", upper)))
    else:
        p.put(db, "default22", saved)
    p.put(db, "revision", base + 1)
    db.execute(
        "INSERT INTO templates22 VALUES(?,?,?,?,?)", (base + 1, v, p.clock(), user, p.enc(saved))
    )
    p.log(db, str(v), "template22", user)
    return dict(ok=True, base=base + 1, text=test["text"])


def make(db, row, vs, seq, mode, *, approved=False):
    check(not is_gift_purchase(row), "礼盒进货不发送厂家通知")
    v = row["vendor"]
    profile = profiles(db).get(str(v))
    check(profile, "该厂家尚未配置试发群")
    if profile.get("formal"):
        check(mode=="自动" and (approved or (row["id"]>profile["floor"] and row["ts"]>=profile["since"])),"正式群仅允许核实后新进货，禁止回放")
    dest = destination(db, v)
    if profile.get("formal"):
        profile["revision"]=dest["revision"]
    check(dest["name"] == profile["group"], "厂家群已改变，请重新核对")
    job = part(row, profile, p.cfg(db, "default22", BASE), vs, seq)
    check(dest["room"] == job["room"])
    return dict(
        job,
        priority=dest["priority"],
        origin=mode,
        receipt_id=row["id"],
        stamp=p.digest(row),
        config=p.cfg(db, "revision", 1),
    )


def verify(db, job, source_rows, vendors):
    # Queued cards retain their original revision. Binding and config are
    # checked separately, and all other fields must still match exactly.
    expected={k:v for k,v in job.items() if k!="id"}
    if "supplier" in job:
        dest=destination(db,job["vendor"])
        check(0 < job["supplier"]["revision"] <= dest["revision"],"厂家群待核实")
        expected["supplier"]=dict(job["supplier"],revision=dest["revision"])
    if job.get("batch29"):
        keys=job.get("receipt_ids",[job["receipt_id"]])
        rows={r["id"]:r for r in source_rows}
        check(set(rows)==set(keys) and len(rows)==len(keys),"合并进货有明细已撤销")
        current=merge(db,[rows[i] for i in keys],vendors,int(job["ref"]))
        check(current==expected,"合并进货明细已改变")
        return
    rows = source_rows
    check(len(rows) == 1, "进货已撤销或明细不存在")
    approved=db.execute("SELECT 1 FROM resend WHERE job=? AND item=?",
                        (job["id"],job["receipt_id"])).fetchone()
    current = make(db, rows[0], vendors, int(job["ref"]), job["origin"],approved=bool(approved))
    check(current == expected, "入库原始数据发生变化")


def insert(db, row, job, mode, user, batch, reason=""):
    now = p.clock()
    key = None
    if job:
        key = p.secrets.token_hex(16)
        job = dict(job, id=key)
        db.execute(
            """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
        VALUES(?,?,?,1,'queued',?,?,?,?,?)""",
            (
                key,
                batch,
                row["doc"],
                now,
                (row["ts"] if mode == "自动" else now) + 1800,
                now,
                p.enc(job),
                user,
            ),
        )
        p.put(db, "seq", int(job["ref"]))
        p.log(db, key, "queued", user)
        if mode=="自动":
            p.center.emit(db,db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone(),"posted")
    db.execute(
        "INSERT INTO parallel_run(item,created,mode,detail,job,reason) VALUES(?,?,?,?,?,?)",
        (row["id"], now, mode, p.enc(row), key, reason),
    )


def replay(db, b, rows, vs, user):
    keys = b["ids"]
    check(
        len(set(keys)) == len(keys) == len(rows) and len(rows) <= 10,
        "仅选 1 至 10 条未撤销进货明细",
    )
    index = {x["id"]: x for x in rows}
    seq = p.cfg(db, "seq", 2200)
    parts = []
    for n, k in enumerate(keys, 1):
        check(
            not db.execute("SELECT 1 FROM parallel_run WHERE item=?", (k,)).fetchone(),
            "该明细已登记，不再重复发送",
        )
        check(not db.execute("SELECT 1 FROM fault232 WHERE code=?",("item-"+str(k),)).fetchone(),"请在异常处理中核对原任务")
        parts.append(make(db, index[k], vs, seq + n, "回放"))
    token = p.digest(parts)
    if b["op"] == "simulate":
        return dict(parts=parts, token=token)
    check(
        b["op"] == "replay" and not p.cfg(db, "paused", False) and b["token"] == token,
        "已暂停或预览已过期",
    )
    batch = p.secrets.token_hex(8)
    for key, job in zip(keys, parts, strict=True):
        insert(db, index[key], job, "回放", user, batch)
    return dict(count=len(keys))


def merge(db, rows, vs, seq):
    jobs=[make(db,r,vs,seq,"自动") for r in rows]
    head=dict(jobs[0],batch29=True)
    if len(rows)==1:return head
    check(all(j["vendor"]==head["vendor"] and j["room"]==head["room"] for j in jobs))
    card=dict(head,items=[j["items"][0] for j in jobs],more=[j["receipt"] for j in jobs[1:]],
              stamp=p.digest(rows),receipt_ids=[r["id"] for r in rows])
    card["text"]=render(card)
    return card


def observe(db, rows, vs):
    routes = profiles(db)
    groups={}
    batches={}
    capable=p.cfg(db,"device",{}).get("cards29") is True
    for row in rows:
        if is_gift_purchase(row):
            continue
        # A missing route must stay held even when the ERP row is edited later.
        code="item-"+str(row["id"])
        if db.execute("SELECT 1 FROM fault232 WHERE code=?",(code,)).fetchone():
            continue
        p.center.inspect_receipt(db,row,vs,routes)
        route = routes.get(str(row["vendor"]))
        if (
            not route
            or route["mode"] == "off"
            or row["id"] <= route["floor"]
            or row["ts"] < route["since"]
        ):
            continue
        if route["mode"] == "sales" and row["origin"] != "开单补货":
            continue
        if db.execute("SELECT 1 FROM parallel_run WHERE item=?", (row["id"],)).fetchone():
            continue
        reason = ""
        job = None
        mode = "观察" if route["mode"] == "observe" else "自动"
        try:
            check(mode != "观察", "只对照，不发送")
            check(p.clock() - row["ts"] < 1800, "超过30分钟，只记录不补发")
            job = make(db, row, vs, p.cfg(db, "seq", 2200) + 1, mode)
        except ValueError as e:
            reason = str(e)
        if not job and mode=="自动" and not row.get("issue") and row["vendor"] in vs and p.clock()-row["ts"]<1800:
            p.center.register(db,code,reason or "商品资料异常",row)
        if not job or not capable:
            insert(db,row,job,mode,0,p.secrets.token_hex(8),reason)
            continue
        # One scan, one source and a tight confirmation window. No rolling merge with existing jobs.
        bucket=next((k for k in batches if k[0]==row["origin"] and abs(row["ts"]-k[1])<=5),None)
        if bucket is None:
            bucket=(row["origin"],row["ts"])
            batches[bucket]=p.secrets.token_hex(8)
        key=(batches[bucket],row["vendor"],job["room"],row["warehouse"])
        groups.setdefault(key,[]).append(row)
    for (batch,*_),lines in groups.items():
        lines.sort(key=lambda r:(r["ts"],r["id"]))
        pos=0
        while pos<len(lines):
            seq=p.cfg(db,"seq",2200)+1
            for n in range(min(4,len(lines)-pos),0,-1):
                chunk=lines[pos:pos+n]
                try:
                    card=merge(db,chunk,vs,seq)
                    break
                except ValueError:
                    if n==1:raise
            insert(db,chunk[0],card,"自动",0,batch)
            key=db.execute("SELECT job FROM parallel_run WHERE item=?",(chunk[0]["id"],)).fetchone()[0]
            for extra in chunk[1:]:
                insert(db,extra,None,"自动",0,batch)
                db.execute("INSERT INTO joined29 VALUES(?,?)",(extra["id"],key))
            pos+=n


def reconcile(db, row, task, actor):
    if "receipt_id" not in task:
        return
    ids = task.get("receipt_ids", [task["receipt_id"]])
    rows = db.execute("""SELECT r.item FROM parallel_run r LEFT JOIN joined29 j ON j.item=r.item
                         WHERE COALESCE(r.job,j.job)=?""", (row["id"],)).fetchall()
    check(sorted(ids) == sorted(x["item"] for x in rows), "合并单明细已变化")
    for item in ids:
        db.execute("UPDATE parallel_run SET reason='已人工发送',reviewer=?,marked=? WHERE item=?",
                   (actor, p.clock(), item))
        p.log(db, row["id"], "manualItem-" + str(item), actor)


def day(db, date):
    start = int(datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=TZ).timestamp())
    rows = []
    query = """SELECT r.*,j.state,j.data,j.updated,j.reason jreason,j.grant_at
        FROM parallel_run r LEFT JOIN jobs j ON j.id=COALESCE(r.job,(SELECT job FROM joined29 WHERE item=r.item))
        WHERE r.created>=? AND r.created<? ORDER BY r.created DESC,r.item DESC"""
    for x in db.execute(query, (start, start + 86400)):
        detail = json.loads(x["detail"])
        job = json.loads(x["data"]) if x["data"] else {}
        rows.append(
            dict(
                **detail,
                created=x["created"],
                mode=x["mode"],
                mark=x["mark"],
                state=x["state"] or "skipped",
                text=job.get("text", ""),
                group=job["supplier"]["group"] if "supplier" in job else ROOMS[job["room"] - 1] if job else "",
                reason=x["jreason"] or x["reason"],
                elapsed=x["updated"] - (detail["ts"] if x["mode"] == "自动" else x["created"])
                if x["state"] == "confirmed"
                else None,
            )
        )
    return dict(date=date, rows=rows)


def scan(path, transaction):
    with p.store(path) as db:
        initialize = p.cfg(db,"faultFloor232") is None
    if initialize:
        upper = watermark(transaction)
    with p.store(path) as db:
        active = [v for v in profiles(db).values() if v["mode"] != "off"]
        if initialize and p.cfg(db,"faultFloor232") is None:
            p.put(db,"faultFloor232",dict(floor=upper,since=p.clock()))
        if not active and not p.center.config(db)["issue"]:
            return
        base = p.cfg(db, "revision", 1)
        floor = min([v["floor"] for v in active]+[p.cfg(db,"faultFloor232")["floor"]])
        cursor = max(floor, p.cfg(db, "cursor22", floor))
    # Overlap the previous page. A unique item key absorbs restarts and late commits.
    rows = read(transaction, floor=max(floor, cursor - 80))
    vs = p.suppliers(transaction) if rows else {}
    with p.store(path) as db:
        if p.cfg(db, "revision", 1) != base:
            return
        observe(db, rows, vs)
        p.center.check_connection(db)
        p.put(db, "cursor22", max([cursor] + [x["id"] for x in rows]))
        p.put(db, "scan22", dict(at=p.clock(), ok=True))


def run(transaction):
    path = (
        Path(os.environ.get("STATE_DIRECTORY", "/var/lib/polaris-knowledge")) / "purchase.sqlite3"
    )

    def work():
        while True:
            try:
                scan(path, transaction)
            except Exception as e:
                try:
                    with p.store(path) as db:
                        p.put(db, "scan22", dict(at=p.clock(), ok=False, reason=type(e).__name__))
                except Exception:
                    pass
            time.sleep(20)

    threading.Thread(target=work, name="parallel-purchase", daemon=True).start()
    p.assurance.start(path, transaction)
    p.channel38.start(path)


OPS = {"supplier31","bind30", "proof", "route", "samples", "simulate", "replay", "report", "mark"}


def admin(path, transaction, b, user):
    op = b["op"]
    vs = p.suppliers(transaction) if op in ("supplier31", "bind30", "proof", "route", "simulate", "replay") else {}
    if op in ("simulate", "replay"):
        check(type(b["ids"]) is list and 1 <= len(b["ids"]) <= 10)
        rows = read(transaction, ids=b["ids"])
    upper = None
    if op == "route" or (op == "supplier31" and b.get("vendor") and b.get("enabled")):
        upper = watermark(transaction)
    if op == "samples":
        rows = read(transaction)
    with p.store(path) as db:
        if op=="supplier31":return manage31(db,b,vs,user,upper)
        if op=="bind30":return bind(db,b,vs,user)
        if op in ("route", "proof"):
            return setting(db, b, vs, user, upper if op == "route" else 0)
        if op in ("simulate", "replay"):
            return replay(db, b, rows, vs, user)
        if op == "samples":
            known = {
                x[0]
                for x in db.execute("SELECT item FROM parallel_run ORDER BY item DESC LIMIT 2000")
            }
            return dict(
                rows=[dict(x, used=x["id"] in known) for x in rows if x["vendor"] == b["vendor"]][
                    :60
                ]
            )
        if op == "mark":
            check(b["mark"] in MARKS)
            check(
                db.execute(
                    "UPDATE parallel_run SET mark=?,reviewer=?,marked=? WHERE item=? AND mark=?",
                    (b["mark"], user, p.clock(), b["item"], b["was"]),
                ).rowcount
                == 1,
                "标注已变化，请刷新核对",
            )
            p.log(db, str(b["item"]), "mark-" + b["mark"], user)
        return day(db, b.get("date") or datetime.now(TZ).date().isoformat())
