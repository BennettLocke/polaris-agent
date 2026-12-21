"""Bounded, read-only preview gateway. No chat messages or user identifiers accepted."""
import hashlib
import hmac
import http.client
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymysql
from flask import g, jsonify, request

INTENTS = {
    "stock": "询问现货或可用库存",
    "product": "咨询商品规格或颜色",
    "pack": "咨询包装或装箱方式",
    "hello": "问候客服",
    "check": "希望协助核对",
    "question": "问题不够明确",
}
CONTEXT = {"current":"本条明确选款", "previous":"承接同一客户的上一款",
           "missing":"没有明确商品", "ambiguous":"多款或规格不明确"}
STATE = {"available":"销售仓有可用库存，只追问数量，不承诺够用",
         "zero":"销售仓暂无可用库存，询问是否需要核实补货，不承诺时间",
         "unknown":"库存无法确认，请人工核实",
         "missing":"需补充款号或颜色", "ambiguous":"需进一步区分款号或颜色",
         "product":"只确认了产品资料，需追问具体需求", "skip":"无需查询库存，需问清诉求"}
MODEL = "mimo-v2.6-pro"
UNITS=('套','件','箱','个','盒','包')
QUANTITY={
    'enough':('当前可用库存能满足您需要的数量，实际以开单时为准。','目前可用库存能满足这个数量，实际以开单时为准。'),
    'short':('目前可用库存不足，您需要帮忙核实补货情况吗？','目前可用库存不足，需要我帮您核实补货情况吗？'),
    'unit':('需要先核对计量单位，方便确认一下包装规格吗？','需要核对计量单位，请问您需要哪种包装规格？')}
STATE.update({k:'只从这两句中选一句原样输出。'+'或'.join(v) for k,v in QUANTITY.items()})
BASE = """ FROM product_sku s JOIN product_spu p ON p.id=s.spu_id
 WHERE s.status='active' AND p.status='active' AND s.deleted_at IS NULL
 AND p.deleted_at IS NULL AND s.is_sellable=1 AND s.is_listed=1"""
SKU = re.compile(r"SJ[0-9]{3,6}")
LOCK = threading.Lock()
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="preview")
JOBS = {}
STARTS = []


def settings():
    root = Path(os.environ.get("CREDENTIALS_DIRECTORY", "/nonexistent"))
    return json.loads((root / "preview").read_text("utf-8"))


def label(value, size):
    s = str(value or "").strip()
    if len(s)>size or re.search(r"[\x00-\x1f<>]|[0-9]{7}|https?://",s,re.I):
        return ""
    return s


def products(q):
    rows = q("SELECT s.sku_no,p.title,s.color"+BASE+" ORDER BY s.id LIMIT 2501").fetchall()
    if len(rows)>2500:
        raise ValueError("catalog")
    return [[r["sku_no"],label(r["title"],60),label(r["color"],24)] for r in rows
            if SKU.fullmatch(r["sku_no"] or "") and label(r["title"],60)]


def lookup(q, sku, intent, context,qty=None,unit=None):
    if not sku:
        return (context if intent in ("stock","product","pack") else "skip"), ""
    rows=q("""SELECT s.id,s.color,s.unit_id,s.is_stock_item,s.inventory_policy,p.title"""
           +BASE+" AND s.sku_no=? LIMIT 2",sku).fetchall()
    if len(rows)!=1:
        return "unknown",""
    r=rows[0]
    title=label(r["title"],60)
    if not title:
        return "unknown",""
    name=" ".join(filter(None,[sku,title,label(r["color"],24)]))
    if intent!="stock":
        return "product",name
    if not r["is_stock_item"] or r["inventory_policy"]!="strict":
        return "unknown",name
    wh=q("SELECT id FROM warehouse WHERE is_enabled=1 AND is_default_sales=1 LIMIT 2").fetchall()
    if len(wh)!=1:
        return "unknown",name
    balances=q("""SELECT available_qty,quantity,reserved_qty,unit_id FROM inventory_balance
                WHERE sku_id=? AND warehouse_id=? LIMIT 2""",r["id"],wh[0]["id"]).fetchall()
    if len(balances)!=1:
        return "unknown",name
    b=balances[0]
    if (b['unit_id']!=r['unit_id'] or any(b[k] is None or b[k]<0 for k in
            ("available_qty","quantity","reserved_qty")) or
            b["quantity"]-b["reserved_qty"]!=b["available_qty"]):
        return "unknown",name
    if qty is not None:
        u=q("SELECT name FROM product_unit WHERE id=? AND is_enabled=1",r["unit_id"]).fetchone()
        if not u or u['name']!=unit:return "unit",name
        if b["available_qty"]>0:return ("enough" if b["available_qty"]>=qty else "short"),name
    return ("available" if b["available_qty"]>0 else "zero"),name


def generate(key, trigger, intent, context, stock):
    system=("你是茶叶包装客服。只写一句可供员工修改的中文回复，口语、简短、礼貌。"
            "不要解释，不要输出引号、英文、数字、网址、订单、报价、联系方式、时间或任何承诺。"
            "不写具体商品名、内部信息和仓库信息。库存有余时用“目前有可用库存”并询问需要多少套。"
            "库存为零用“暂时没有可用库存”并询问是否需要核实补货。"
            "状态不明时只说需要核实。缺款或有歧义时追问款号、规格或颜色，不能断言库存。"
            "其他咨询根据意图追问需要核对的细节。")
    if stock in QUANTITY:
        system="你是茶叶包装客服。已核对需求量，按给出的两个可选回复只选一句原样返回，不加引号或解释。"
    message="。".join(["群内提及客服" if trigger=="mention" else "等待人工超时",
                      INTENTS[intent],CONTEXT[context],STATE[stock]])
    payload={"model":MODEL,"max_tokens":700,"system":system,
             "messages":[{"role":"user","content":message}]}
    conn=http.client.HTTPSConnection("token-plan-cn.xiaomimimo.com",timeout=22)
    try:
        conn.request("POST","/anthropic/v1/messages",json.dumps(payload).encode(),
                     {"Content-Type":"application/json","x-api-key":key,"anthropic-version":"2023-06-01"})
        r=conn.getresponse()
        if r.status!=200:
            raise ValueError("provider")
        out=json.loads(r.read(65536))
        if out.get("stop_reason") not in ("end_turn","stop_sequence"):
            raise ValueError("truncated")
        return "".join(t["text"] for t in out["content"] if t["type"]=="text").strip()
    finally:
        conn.close()


def safe(text, stock, intent):
    if stock in QUANTITY:return text in QUANTITY[stock]
    if not isinstance(text,str) or not re.fullmatch(r"[\u3400-\u9fff，。！？、～]{6,76}",text):
        return False
    if re.search(r"承诺|保证|一定|肯定|成本|价|元|钱|折扣|退款|人工智能|账号|地址|密码|电话|联系|订单|单号|已[下发付转查]|发货|包邮|送达|今天|明[天早]|后天|到货|天内|仓库|下单|系统|敏感|内部|利润|转账|足够|充足|锁定|预留|[零一二两三四五六七八九十百千万]+[套餐个件箱包天盒]",text):
        return False
    if stock=="available":
        return ("目前有可用库存" in text and re.search("多少|数量|几套",text) is not None
                and not re.search("没|无|不|缺|断货|售罄|补货|暂无|无法",text))
    if stock=="zero":
        return ("暂时没有可用库存" in text and not re.search("现货|有货|可用库存充|可供",text))
    if re.search("有货|有现货|没货|缺货|售罄|有库存|无库存|暂无|有可用|现货充|可以发|供应|断货|余量",text):
        return False
    if stock=="unknown":
        return bool(re.search("核实|确认|核对|查询|查一下",text))
    if stock in ("missing","ambiguous"):
        return bool(re.search("款|颜色|型号|规格|编号|商品",text))
    return bool(re.search("请问|需要|方便|想|哪|什么|核对|您好|帮助",text))


def draft(key, trigger, intent, context, stock, product):
    source="mimo"
    try:
        text=generate(key,trigger,intent,context,stock)
        if not safe(text,stock,intent):
            source="guard"
    except Exception:
        source="fallback"
    if source!="mimo":
        text={"missing":"请问您想了解哪款包装？方便提供款号或颜色吗？",
              "ambiguous":"方便发一下具体款号和颜色吗？我帮您核对。",
              "available":"这款目前有可用库存，请问您需要多少套？",
              "zero":"这款暂时没有可用库存，需要帮您核实补货情况吗？",
              "unknown":"这款需要再核实一下，方便确认一下款号和颜色吗？",
              "product":"请问您想了解这款的哪项规格？",
              "skip":"您好，请问需要帮您核对什么？",**{k:v[0] for k,v in QUANTITY.items()}}[stock]
    return dict(state="ready",source=source,draft=text,stock=stock,product=product,
                model=MODEL if source=="mimo" else "",checked=int(time.time()))


def reset_for_tests():
    with LOCK:
        JOBS.clear()
        STARTS.clear()


def register(app,file,transaction,require):
    @app.post("/api/polaris-agent/preview")
    def preview():
        body=g.body
        auth=request.headers.get("Authorization","")
        require(re.fullmatch(r"Bearer [A-Za-z0-9_-]{48}",auth),401)
        try:
            cfg=settings()
        except (OSError,ValueError):
            return jsonify(error="disabled"),503
        require(cfg["station"]==g.sid and hmac.compare_digest(
            hashlib.sha256(auth[7:].encode()).hexdigest(),cfg["digest"]),401)
        op=body.get("op")
        fields={"station","op"}
        if op=="catalog":
            require(set(body)==fields)
        else:
            require(op in ("draft","poll") and isinstance(body.get("job"),str)
                    and re.fullmatch("[0-9a-f]{32}",body["job"]))
            fields.add("job")
            if op=="draft":
                fields.update(["intent","sku","context","trigger"])
                if 'qty' in body:
                    fields.update(('qty','unit'))
                    require(type(body['qty']) is int and 1<=body['qty']<=999999 and
                            body.get('unit') in UNITS and body.get('intent')=='stock' and body.get('sku'))
                require(set(body)==fields and all(type(v) is str for k,v in body.items() if k!='qty'))
                sku,context=body["sku"],body["context"]
                require(body["intent"] in INTENTS and body["trigger"] in ("mention","timeout")
                        and context in CONTEXT and (not sku or SKU.fullmatch(sku))
                        and bool(sku)==(context in ("current","previous")))
            require(set(body)==fields)
        try:
            with transaction(file) as q:
                if not file:
                    q("START TRANSACTION READ ONLY")
                ok=q("""SELECT station FROM polaris_device WHERE station=? AND revoked=0 AND paused=0
                        AND local_pause=0 AND desktop='online' AND seen>=? AND applied=revision""",
                     g.sid,int(time.time())-90).fetchone()
                require(ok,403)
                if op=="catalog":
                    return jsonify(items=products(q))
                now=time.monotonic()
                job=body["job"]
                with LOCK:
                    for k in list(JOBS):
                        if now-JOBS[k][0]>900:
                            del JOBS[k]
                    if job in JOBS:
                        _,previous,work=JOBS[job]
                        require(op=="poll" or previous==body,409)
                        if work.done():
                            return jsonify(work.result())
                        return jsonify(state="pending")
                    require(op=="draft",404)
                    STARTS[:]=[t for t in STARTS if now-t<3600]
                    if (len(STARTS)>=50 or sum(t>now-60 for t in STARTS)>=8
                            or sum(not r[2].done() for r in JOBS.values())>=3):
                        return jsonify(error="busy"),429
                    stock,product=lookup(q,sku,body["intent"],context,body.get('qty'),body.get('unit'))
                    work=POOL.submit(draft,cfg["mimo"],body["trigger"],body["intent"],
                                     context,stock,product)
                    STARTS.append(now)
                    JOBS[job]=(now,body,work)
                    return jsonify(state="pending")
        except (OSError,ValueError,TimeoutError,pymysql.MySQLError):
            return jsonify(error="unavailable"),503
