"""Shared by the isolated website service and B. No free-form message field."""

import re
from decimal import Decimal

VERSION = "0.25.1"
ROOMS = ("北极星测试群", "北极星测试群2", "北极星测试群3")
ACTIONS = ("进货", "追加", "更正", "取消")
UNITS = (
    "套",
    "个",
    "张",
    "捆",
    "斤",
    "件",
    "只",
    "包",
    "箱",
    "袋",
    "盒",
    "条",
    "本",
    "卷",
    "公斤",
    "千克",
    "克",
    "米",
    "瓶",
    "对",
)
SAMPLES = (("SJ1111", "300", "套"), ("SJ1047", "200", "套"), ("SJ2026", "100", "套"))


def check(ok, msg="请检查通知字段"):
    if not ok:
        raise ValueError(msg)


def line(code, amount, unit):
    check(type(code) is str and re.fullmatch("SJ[0-9]{3,6}", code), "仅支持标准 SJ 款号")
    check(
        type(amount) is str
        and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?", amount)
        and Decimal(amount) > 0,
        "数量应大于零，至多三位小数",
    )
    check(unit in UNITS, "计量单位待核对")
    return code + "需" + format(Decimal(amount).normalize(), "f") + unit


CENTER = "北极星通知中心"
TARGETS = ROOMS + (CENTER,)
EVENTS = {"sent": "进货通知已发送", "posted": "进货已入库", "review": "进货通知待核对", "failed": "进货通知未发出"}


FAULTS = ("未找到厂家","厂家归属冲突","厂家未绑定群","群聊未找到","存在同名群","搜索结果不确定",
          "商品资料异常","发送待核对","确认未发送","通知已过期","设备恢复","群配置变化")


DUTY_TEXT = {
    "standard": {
        "night":"收到，设计师已下班，我已通知同事，明天上班后会尽快联系您。",
        "dawn":"收到，我已通知同事，设计师今天上班后会尽快联系您。",
        "morning":"早上好，设计师即将上班，我已通知同事，稍后会联系您。",
    },
    "short": {
        "night":"收到，已通知设计师，明天上班后联系您。",
        "dawn":"收到，已通知设计师，今天上班后联系您。",
        "morning":"早上好，设计师即将上班，稍后联系您。",
    },
}


MAX_ROOM=204
GROUP_PATTERN=r"[\u3400-\u9fffA-Za-z0-9（）()【】· _\-&+]{2,24}"

def group_name(name):
    return (type(name) is str and name==name.strip() and re.fullmatch(GROUP_PATTERN,name)
            and not re.fullmatch(r"[0-9 ]+",name) and "  " not in name)

def duty_text(task):
    x=task["duty"]
    g=x["room"]
    check(type(g) is int and (1<=g<=3 or 5<=g<=MAX_ROOM))
    fields={"room","anchor","window","phase","style"}
    if g>4:
        fields.update(("group","revision"))
        check(group_name(x["group"]) and x["group"] not in TARGETS and type(x["revision"]) is int and x["revision"]>0)
    check(set(x)==fields and type(task["room"]) is int)
    check(re.fullmatch(r"[a-f0-9]{32}",x["anchor"]) and re.fullmatch(r"[a-f0-9]{32}",x["window"]))
    check(not task["items"] and re.fullmatch("[0-9]{4}",task["ref"]) and
          not any(k in task for k in ("trial","receipt","alert","event","manual","original")))
    check(x["style"] in DUTY_TEXT)
    if task["kind"]=="值班提醒":
        check(task["room"]==4 and x["phase"]=="notice")
        return "值班待跟进，"+(ROOMS[g-1] if g<4 else x["group"])+"有新消息，测试"+task["ref"]
    check(task["kind"]=="下班回复" and task["room"]==x["room"] and x["phase"] in DUTY_TEXT[x["style"]])
    return DUTY_TEXT[x["style"]][x["phase"]]


def supplier_card(task):
    if "supplier" not in task:
        return False
    x=task["supplier"]
    check(type(x) is dict and set(x)=={"group","revision"})
    check(group_name(x["group"]) and x["group"] not in TARGETS)
    check(type(x["revision"]) is int and x["revision"]>0)
    check(type(task["room"]) is int and 4<task["room"]<=MAX_ROOM)
    check(task["kind"]=="进货" and "receipt" in task and task["receipt"]["template"].startswith(DEFAULT_TEMPLATE))
    check(not any(k in task for k in ("trial","event","alert","manual","duty","original")))
    check(task.get("origin","自动")=="自动")
    return True


def report_text(task):
    """Only dated counts, never a caller-supplied message or a supplier address."""
    x=task["report33"]
    check(type(x) is dict and set(x)=={"day","sent","waiting","failed","missing","mismatch","duplicate"})
    check(type(x["day"]) is str and re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]",x["day"]))
    check(type(task["ref"]) is str and re.fullmatch("[0-9]{4}",task["ref"]))
    check(all(type(n) is int and 0<=n<=99999 for k,n in x.items() if k!="day"))
    check(task["kind"] in ("进货日报","进货核对提醒") and task["items"]==[])
    check(not any(k in task for k in ("supplier","receipt","alert","event","duty","more","manual","trial")))
    rows=[task["kind"]+" "+x["day"],
          "已送达{sent}行，待发{waiting}行，异常{failed}行".format(**x),
          "漏发{missing}行，差异{mismatch}行，重复{duplicate}行".format(**x),
          "编号"+task["ref"]+"，详见通知中心"]
    check(max(map(len,rows))<=32)
    return "\n".join(rows)


REMINDER_SLOTS = ("evening", "night", "morning")
REMINDER_FIELD = re.compile(r"^[A-Za-z0-9.\u3400-\u9fff·+\-/ ]*$")


def _reminder_field(value, limit, optional=False):
    check(type(value) is str and (optional or bool(value)) and len(value) <= limit, "提醒字段为空或过长")
    check(value == value.strip() and "  " not in value, "提醒字段空白格式无效")
    check(bool(REMINDER_FIELD.fullmatch(value)), "提醒字段含不支持的字符")
    check(
        not re.search(r"[0-9]{7,}|https?|www|@", value, re.I),
        "提醒字段含受限内容",
    )
    return value


def work_reminder_text(task):
    """Structured UV work reminder. Server and B independently render and verify."""
    x = task["work_reminder"]
    keys = {
        "slot",
        "date",
        "group",
        "formal",
        "revision",
        "is_test",
        "today_total",
        "today_made",
        "today_unmade",
        "yesterday_unmade",
        "older_unmade",
        "items",
        "truncated_total",
    }
    check(type(x) is dict and set(x) == keys, "工作提醒结构不完整")
    check(task.get("kind") == "工作提醒" and task.get("items") == [], "工作提醒任务类型错误")
    check(type(task.get("ref")) is str and bool(re.fullmatch(r"[0-9]{4}", task["ref"])), "工作提醒编号无效")
    check(
        not any(
            k in task
            for k in (
                "supplier",
                "receipt",
                "alert",
                "event",
                "duty",
                "more",
                "manual",
                "trial",
                "original",
                "center31",
                "report33",
                "channel_reply",
            )
        ),
        "工作提醒不可混用其他任务字段",
    )
    slot = x["slot"]
    check(slot in REMINDER_SLOTS, "工作提醒时段无效")
    date = x["date"]
    check(type(date) is str and bool(re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", date)), "工作提醒日期无效")
    formal = x["formal"]
    check(type(formal) is bool and type(x["is_test"]) is bool, "工作提醒标记无效")
    room = task.get("room")
    check(type(room) is int, "工作提醒群编号无效")
    if formal:
        check(
            4 < room <= MAX_ROOM
            and group_name(x["group"])
            and x["group"] not in TARGETS
            and type(x["revision"]) is int
            and x["revision"] > 0,
            "正式工作群校验失败",
        )
    else:
        check(
            1 <= room <= 3
            and x["group"] == ROOMS[room - 1]
            and type(x["revision"]) is int
            and x["revision"] == 0,
            "测试工作群校验失败",
        )
    for k in ("today_total", "today_made", "today_unmade", "yesterday_unmade", "older_unmade", "truncated_total"):
        check(type(x[k]) is int and 0 <= x[k] <= 99999, "工作提醒计数无效")
    raw_items = x["items"]
    check(type(raw_items) is list and len(raw_items) <= 10, "工作提醒清单条数超限")
    if slot == "evening":
        check(len(raw_items) == 0 and x["truncated_total"] == 0, "傍晚提醒不含明细清单")

    suffix = "（试发）" if x["is_test"] else ""
    rows = []
    if slot == "evening":
        rows.append(f"UV工单提醒·傍晚 {date}{suffix}")
        if x["today_unmade"] > 0:
            rows.append(f"今日共{x['today_total']}单，已完成{x['today_made']}单，待完成{x['today_unmade']}单")
            rows.append("请安排进度，明细请看北极星网站")
        else:
            rows.append(f"今日共{x['today_total']}单，已全部完成，无待做工单")
    elif slot == "night":
        rows.append(f"UV工单提醒·晚间 {date} 待做{x['today_unmade']}单{suffix}")
        if x["today_unmade"] == 0:
            check(len(raw_items) == 0 and x["truncated_total"] == 0)
            rows.append(f"今日共{x['today_total']}单，已全部完成，无待做工单")
        else:
            for idx, item in enumerate(raw_items, 1):
                check(type(item) is dict and set(item) == {"customer", "goods", "qty", "tag"})
                customer = _reminder_field(item["customer"], 12, True)
                goods = _reminder_field(item["goods"], 16, False)
                tag = _reminder_field(item["tag"], 12, True)
                qty = item["qty"]
                check(type(qty) is int and 0 <= qty <= 999999)
                label = f"{customer} {goods}" if customer else goods
                line_text = f"{idx}. {label} {qty}套" + (f"（{tag}）" if tag else "")
                rows.append(line_text)
            if x["truncated_total"] > 0:
                check(x["truncated_total"] == x["today_unmade"] and x["today_unmade"] > len(raw_items))
                rows.append(f"……等共 {x['truncated_total']} 单，其余请看北极星网站")
            elif not raw_items:
                rows.append("明细请看北极星网站")
    else:
        rows.append(f"UV工单提醒·遗留 {date} 昨日{x['yesterday_unmade']}单{suffix}")
        if x["yesterday_unmade"] == 0 and x["older_unmade"] == 0:
            check(len(raw_items) == 0 and x["truncated_total"] == 0)
            rows.append("昨日礼盒工单已全部完成，无遗留积压")
        else:
            if x["yesterday_unmade"] == 0:
                check(len(raw_items) == 0 and x["truncated_total"] == 0)
                rows.append("昨日礼盒工单已完成，无新增遗留")
            else:
                for idx, item in enumerate(raw_items, 1):
                    check(type(item) is dict and set(item) == {"customer", "goods", "qty", "tag"})
                    customer = _reminder_field(item["customer"], 12, True)
                    goods = _reminder_field(item["goods"], 16, False)
                    tag = _reminder_field(item["tag"], 12, True)
                    qty = item["qty"]
                    check(type(qty) is int and 0 <= qty <= 999999)
                    label = f"{customer} {goods}" if customer else goods
                    line_text = f"{idx}. {label} {qty}套" + (f"（{tag}）" if tag else "")
                    rows.append(line_text)
                if x["truncated_total"] > 0:
                    check(x["truncated_total"] == x["yesterday_unmade"] and x["yesterday_unmade"] > len(raw_items))
                    rows.append(f"……等共 {x['truncated_total']} 单，其余请看北极星网站")
                elif not raw_items:
                    rows.append("昨日遗留明细请看北极星网站")
            if x["older_unmade"] > 0:
                rows.append(f"另前日及更早积压 {x['older_unmade']} 单")

    check(2 <= len(rows) <= 12, "工作提醒行数超限")
    check(all(1 <= len(r) <= 36 for r in rows), "工作提醒单行超过36字")
    msg = "\n".join(rows)
    check(len(msg) <= 600, "工作提醒总长超过600字")
    return msg


def channel_reply_text(task):
    """Validated Polaris Brain channel reply. Server and B independently verify."""
    x = task["channel_reply"]
    keys = {"group", "formal", "revision", "token", "reply", "denied"}
    check(type(x) is dict and set(x) == keys, "大脑回复结构不完整")
    check(task.get("kind") == "大脑回复" and task.get("items") == [], "大脑回复任务类型错误")
    check(type(task.get("ref")) is str and bool(re.fullmatch(r"[0-9]{4}", task["ref"])), "大脑回复编号无效")
    check(
        not any(
            k in task
            for k in (
                "supplier",
                "receipt",
                "alert",
                "event",
                "duty",
                "more",
                "manual",
                "trial",
                "original",
                "center31",
                "report33",
                "work_reminder",
            )
        ),
        "大脑回复不可混用其他任务字段",
    )
    check(type(x["formal"]) is bool and type(x["denied"]) is bool, "大脑回复标记无效")
    check(type(x["token"]) is str and bool(re.fullmatch(r"[a-f0-9]{32}", x["token"])), "大脑回复幂等键无效")
    room = task.get("room")
    check(type(room) is int, "大脑回复群编号无效")
    if x["formal"]:
        check(
            4 < room <= MAX_ROOM
            and group_name(x["group"])
            and x["group"] not in TARGETS
            and type(x["revision"]) is int
            and x["revision"] > 0,
            "正式群大脑回复校验失败",
        )
    else:
        check(
            1 <= room <= 3
            and x["group"] == ROOMS[room - 1]
            and type(x["revision"]) is int
            and x["revision"] == 0,
            "测试群大脑回复校验失败",
        )
    reply = x["reply"]
    check(type(reply) is str and 1 <= len(reply) <= 500, "大脑回复为空或超长")
    check("\r" not in reply and "@" not in reply and "＠" not in reply, "大脑回复含受限字符")
    check(all(c == "\n" or c.isprintable() for c in reply), "大脑回复含不可打印字符")
    rows = reply.split("\n")
    check(1 <= len(rows) <= 12, "大脑回复行数超限")
    if len(rows) == 1:
        check(1 <= len(rows[0]) <= 28 and rows[0] == rows[0].strip(), "单行大脑回复超过28字")
    else:
        check(all(1 <= len(r) <= 36 and r == r.strip() for r in rows), "大脑回复单行超过36字")
    return reply


def render(task):
    check("report33" not in task or "center31" in task)
    if "work_reminder" in task:
        return work_reminder_text(task)
    if "channel_reply" in task:
        return channel_reply_text(task)
    if "center31" in task:
        x=task["center31"]
        check(type(x) is dict and set(x)=={"room","group","revision"} and type(x["room"]) is int and type(x["revision"]) is int)
        check((x["room"]==4 and x["group"]==CENTER and x["revision"]==0) or
              (4<x["room"]<=MAX_ROOM and group_name(x["group"]) and x["group"] not in TARGETS and x["revision"]>0))
        check(task["room"]==4 and task["kind"] in ("值班提醒","内部通知","异常提醒","进货日报","进货核对提醒")
              and not task.get("trial") and not task.get("manual") and not task.get("alert",{}).get("demo"))
        if "report33" in task:return report_text(task)
        raw=render({k:v for k,v in task.items() if k!="center31"})
        lead,sep,number=raw.rpartition("测试"+task["ref"])
        check(sep)
        return lead+"编号"+task["ref"]+number
    formal=supplier_card(task)
    if "more" in task:
        return combined(task)
    if "duty" in task:
        return duty_text(task)
    if task.get("kind") in ("群定位","异常提醒"):
        room=task["room"]
        check(type(room) is int and room in (1,2,3,4) and task["items"]==[])
        check("receipt" not in task and "event" not in task and re.fullmatch("[0-9]{4}",task["ref"]))
        if task["kind"]=="群定位":
            check(task.get("trial") is True and task.get("manual")=="search")
            return "仅定位"+TARGETS[room-1]
        x=task["alert"]
        check(room==4 and set(x)=={"reason","product","detail","demo"} and type(x["demo"]) is bool)
        check(x["reason"] in FAULTS)
        return "\n".join([("模拟异常" if x["demo"] else "进货异常")+"："+x["reason"],
                          "商品："+field(x["product"],23),"说明："+field(x["detail"],22),
                          "测试"+task["ref"]+"请核对"])
    if "event" in task or task.get("room")==4:
        check("event" in task)
        return internal(task)
    check(task["kind"] in ACTIONS and type(task["room"]) is int and (formal or 1 <= task["room"] <= 3))
    check(type(task["ref"]) is str and re.fullmatch("[0-9]{4}", task["ref"]))
    check(task["format"] in ("简短", "核对"))
    check(1 <= len(task["items"]) <= 4)
    body = "，".join(line(*item) for item in task["items"])
    if "receipt" in task:
        return notification(task)
    msg = (
        task["kind"]
        + "测试"
        + task["ref"]
        + "单"
        + body
        + ("请勿备货" if task["format"] == "简短" else "仅核对勿备货")
    )
    if task.get("original"):
        check(re.fullmatch("[0-9]{4}", task["original"]))
        msg = msg.replace("单", "单原" + task["original"] + "单", 1)
    check(len(msg) <= 39, "通知过长，请拆分明细")
    return msg


def matches_stored(task):
    """Reconcile archived cards and in-flight jobs against their own internal reference."""
    body = render(task)
    return task["text"] == body or (
        supplier_card(task) and task["text"] == body + "（单号" + task["ref"] + "）"
    )


def from_queue(task):
    # During a rolling upgrade, never paste a legacy reference into WeCom.
    if "supplier" in task:
        check(matches_stored(task))
        task = dict(task, text=render(task))
    return validate(task)


def validate(task):
    check(type(task) == dict and re.fullmatch("[a-f0-9]{32}", task["id"]))
    check(task["text"] == render(task))
    return task


# The desktop and service independently render the same fields. Never accept
# unstructured chat text or a customer/supplier-provided order note as a message.
DEFAULT_TEMPLATE = "商品：{商品}\n颜色：{颜色}\n进货：{进货量}\n备注：送至{仓库}"
LEGACY_TEMPLATE = "{商品明细}送{仓库}"
DETAIL = "{商品}{颜色}{数量}{单位}{整件}"
FIELDS = (
    "进货量",
    "商品明细",
    "商品",
    "颜色",
    "数量",
    "单位",
    "整件",
    "仓库",
    "厂家",
    "进货备注",
    "到货时间",
)
SAFE = r"[A-Za-z0-9.，。！、：·（）\-\u3400-\u9fff]"
TOKEN = re.compile(r"\{([^{}]+)\}")


def field(value, size=20, optional=False):
    check(type(value) is str and (optional or value) and len(value) <= size, "字段为空或过长")
    check(re.fullmatch(SAFE + "*", value), "字段含不支持的字符")
    check(
        not re.search(r"[0-9]{7,}|https?|www|[Ss][Jj][0-9]{3,}|备货|进货测试", value, re.I),
        "请勿填入联系方式、款号或备货指令",
    )
    return value


def pattern(value):
    check(isinstance(value, str) and 0 < len(value) <= 128, "请填写通知模板")
    names = TOKEN.findall(value)
    check(all(n in FIELDS for n in names) and len(names) == len(set(names)), "模板变量未知或重复")
    if "\n" in value:
        check(value.startswith(DEFAULT_TEMPLATE), "请保留商品、颜色、进货、备注四行和仓库")
        tail = value[len(DEFAULT_TEMPLATE):]
        check(re.fullmatch(r"(?:[，、]?\{(?:进货备注|到货时间)\}){0,2}", tail), "备注仅可追加进货备注、到货时间")
        return value
    check("进货量" not in names, "请使用四行模板")
    field(TOKEN.sub("", value), 28, True)
    value = value.replace("{商品明细}", DETAIL)
    for n in ("商品", "颜色", "数量", "单位", "仓库"):
        check(value.count("{" + n + "}") == 1, "需包含一次商品、颜色、数量、单位和仓库")
    check("{数量}{单位}" in value, "数量与单位必须相邻")
    check(value.count("{整件}") <= 1, "整件变量重复")
    return value


def notification(task):
    r = task["receipt"]
    check(task["kind"] == "进货" and len(task["items"]) == 1 and not task.get("original"))
    sku, amount, unit = task["items"][0]
    check(
        type(r) is dict
        and set(r)
        == {"title", "color", "warehouse", "vendor", "pack", "template", "note", "arrival"}
    )
    qty = Decimal(amount)
    whole = ""
    if r["pack"]:
        check(
            type(r["pack"]) is int and 1 < r["pack"] <= 1000000 and qty % r["pack"] == 0,
            "整件与进货数量不一致",
        )
        whole = "共" + str(int(qty / r["pack"])) + "件"
    values = {
        "商品": field(r["title"]),
        "颜色": field(r["color"]),
        "仓库": field(r["warehouse"]),
        "数量": format(qty.normalize(), "f"),
        "单位": unit,
        "整件": whole,
        "进货量": whole[1:] if whole else format(qty.normalize(), "f") + unit,
        "厂家": field(r["vendor"], 48),
        "进货备注": field(r["note"], 10, True),
        "到货时间": field(r["arrival"], 10, True),
    }
    fmt = pattern(r["template"])
    for name in ("进货备注", "到货时间"):
        check("{" + name + "}" not in fmt or values[name], "请先填写" + name)
    body = TOKEN.sub(lambda m: values[m.group(1)], fmt)
    if "\n" in fmt:
        suffix = "" if supplier_card(task) else "（测试" + task["ref"] + "，请勿备货）"
        msg = body + suffix
        check(max(map(len, msg.split("\n"))) <= 32, "单行超过32字，请缩短备注或转人工")
        return msg
    msg = "进货测试" + task["ref"] + "单" + sku + body + "请勿备货"
    check(len(msg) <= 39, "通知超过 39 字，请缩短模板或转人工")
    return msg


def combined(task):
    """Keep one four-line card. The three list positions refer to the same ERP line."""
    extra=task["more"]
    check(type(extra) is list and 1<=len(extra)<=3 and len(task["items"])==len(extra)+1)
    check(task["kind"]=="进货" and type(task["room"]) is int and (supplier_card(task) or task["room"] in (1,2,3)))
    check(not any(k in task for k in ("event","alert","duty","trial","manual","original")))
    lead=task["receipt"]
    check(lead["template"].startswith(DEFAULT_TEMPLATE))
    fields=[]
    for item,r in zip(task["items"],[lead,*extra],strict=True):
        check(all(r[k]==lead[k] for k in ("warehouse","vendor","template","note","arrival")))
        single={k:v for k,v in task.items() if k!="more"}
        single.update(items=[item],receipt=r)
        fields.append(render(single).split("\n"))
    titles,colors,amounts=([x[i].split("：",1)[1] for x in fields] for i in range(3))
    check(not any("、" in x for x in titles+colors))
    check(len(set(zip(titles,colors)))==len(fields),"同名同色明细单独发")
    same=len(set(titles))==1
    amounts=[c+a for c,a in zip(colors,amounts)] if same else amounts
    rows=["商品："+(titles[0] if same else "、".join(titles)),"颜色："+"、".join(colors),
          "进货："+"、".join(amounts),fields[0][3]]
    check(all(len(x)<=32 for x in rows) and len("\n".join(rows))<=100,"合并行过长")
    return "\n".join(rows)


def internal(task):
    """Internal events cannot be addressed to suppliers or carry arbitrary body text."""
    e = task["event"]
    check(type(task["room"]) is int and task["room"] == 4 and task["kind"] == "内部通知")
    check(not task.get("items") and "receipt" not in task and not task.get("original"))
    check(set(e) == {"type","vendor","title","color","amount","warehouse","time","source","style"})
    check(e["type"] in EVENTS and e["style"] in ("商品优先","厂家优先"))
    check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",e["time"]))
    check(re.fullmatch(r"[0-9]{4}",task["ref"]) and re.fullmatch(r"[0-9]{4}",e["source"]))
    check(e["source"]!=task["ref"])
    check(re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?(?:"+"|".join(UNITS)+")",e["amount"]))
    a = "厂家：" + field(e["vendor"], 24) + "，送至" + field(e["warehouse"])
    b = "商品：" + field(e["title"]) + field(e["color"]) + e["amount"]
    rows = [EVENTS[e["type"]], a, b, "测试"+task["ref"]+"原单"+e["source"]+" "+e["time"]]
    if e["style"]=="商品优先":
        rows[1],rows[2]=b,a
    check(max(map(len,rows))<=32, "内部通知单行过长")
    return "\n".join(rows)
