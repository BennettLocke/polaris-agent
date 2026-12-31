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


def utf16_len(value):
    return len(value.encode("utf-16-le")) // 2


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
GROUP_PATTERN=r"[\u3400-\u9fffA-Za-z0-9（）()【】· _—－\-&+]{2,24}"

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
    check(not task["items"] and re.fullmatch("[0-9]{4,10}",task["ref"]) and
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
    check(type(task["ref"]) is str and re.fullmatch("[0-9]{4,10}",task["ref"]))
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


# Standalone receiver and bundled contract22 have separate deployment roots.
def safe_spec(value):
    if type(value) is not str or not re.fullmatch(
        r"[一-鿿A-Za-z0-9 +()（）\[\]【】,，、.:：;；_/×*·%\-]{1,80}", value
    ):
        return False
    if value != value.strip() or "  " in value or not re.search("[一-鿿A-Za-z]", value):
        return False
    compact = re.sub("[^一-鿿A-Za-z0-9]", "", value)
    if re.search(
        r"收件|收货|收信|寄件|买家|客户姓名|地址|住址|电话|手机|旺旺|淘宝号|账号|备注|留言|联系|姓名|身份证|证件号|邮编|门牌|小区|单元|街道|先生|女士|微信|快递|物流|运单|订单|交易编号|[省市县路街巷村镇栋楼室]|区.{0,15}[0-9]|[0-9]号|https?|www|[0-9]{7}|[0-9](?:[^一-鿿A-Za-z0-9]*[0-9]){9}|打印状态", value, re.IGNORECASE
    ) or re.search(r"收件|收货|地址|电话|手机|旺旺|备注|留言|联系|姓名|买家|身份证|微信|订单", compact):
        return False
    return not re.fullmatch("[一-鿿]{1,3}", value) or bool(re.search("[茶盒袋罐装包纸膜色]", value))


PRINT_LABELS = {"unprinted": "快递单未打", "partial": "部分打印", "issued": "已取号未打",
                "unknown": "打印状态不明"}
PRINT_WARNINGS = {
    "missing": "尚无采集数据，请确认千牛页面已打开",
    "stale": "数据已过期，请检查页面是否休眠或已关闭",
    "hidden": "千牛页面已隐藏或最小化",
    "login": "千牛登录拦截，已停读",
    "qr": "千牛需扫码登录，已停读",
    "slider": "千牛滑块验证拦截，已停读",
    "captcha": "千牛验证码拦截，已停读",
    "error": "千牛页面异常，已停读",
    "loading": "页面加载中，清单不全",
    "empty": "页面空表，订单总数未核实",
    "incomplete": "清单不全，无法核实订单",
    "conflict": "采集会话冲突，请重新配对",
}


def split_print_upload(upload):
    """Keep relay metadata outside the strict 0.37.15 work reminder schema."""
    check(type(upload) is dict)
    s = upload.copy()
    source = s.pop("source", "")
    total = s.pop("total", None)
    check_print_snapshot(s)
    if "source" in upload:
        check(type(source) is str and re.fullmatch("[a-f0-9]{32}", source))
        check(s["state"] in ("hidden", "visible", "complete"))
    if "total" in upload:
        check(s["state"] in ("visible", "complete") and type(total) is int)
        check(1 <= s["count"] <= total <= 10000)
        check(s["state"] != "complete" or total == s["count"])
    return s, source, total


def check_print_snapshot(s):
    check(type(s) is dict and set(s) == {"state", "captured_at", "page", "count", "rows"})
    check(type(s["captured_at"]) is int and 0 < s["captured_at"] < 4102444800000)
    state = s["state"]
    check(type(state) is str and state in (*PRINT_WARNINGS, "visible", "complete"))
    check(type(s["rows"]) is list and len(s["rows"]) <= 15)
    check(all(type(s[k]) is int and 0 <= s[k] <= 100 for k in ("page", "count")))
    if state in PRINT_WARNINGS:
        check(not s["page"] and not s["count"] and not s["rows"])
        return
    check(s["page"] and (s["count"] or state == "complete"))
    for r in s["rows"]:
        check(type(r) is dict and set(r) == {"code", "sku", "qty", "printing"})
        check(type(r["code"]) is str and re.fullmatch("B[0-9]{3}", r["code"])
              and 1 <= int(r["code"][1:]) <= s["count"])
        check(safe_spec(r["sku"]))
        check(type(r["printing"]) is str and r["printing"] in PRINT_LABELS)
        check(type(r["qty"]) is int and 0 <= r["qty"] <= 999)
    if state == "complete":
        check(s["page"] == 1 and len({r["code"] for r in s["rows"]}) == s["count"] == len(s["rows"]))
        check(all(r["sku"] != "unknown" and r["qty"] and r["printing"] == "unprinted"
                  for r in s["rows"]))


def print_text(x):
    s = x["qianniu_print"]
    check_print_snapshot(s)
    check(type(x["note"]) is str and re.fullmatch("[一-鿿，。！、]{0,24}", x["note"]))
    check(type(x["updated"]) is str and re.fullmatch(r"未收到|20[0-9]{2}-[01][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9]", x["updated"]))
    rows = ["【今日待打印快递清单】" + ("（试发）" if x["is_test"] else "")]
    if s["state"] == "complete":
        rows.append(f"已核实待打印 {s['count']} 笔")
    elif s["state"] == "visible":
        rows.append(f"清单不全，第 {s['page']} 页可见 {s['count']} 笔，分页总数待核对")
        rows.append("仅列待打及待核项，最多 15 行")
    else:
        rows.append(PRINT_WARNINGS[s["state"]])
    for r in s["rows"]:
        sku = "规格待核" if r["sku"] == "unknown" else r["sku"]
        rows.append(f"{r['code']} {sku} × {r['qty'] or '?'}（{PRINT_LABELS[r['printing']]}）")
    rows.append("上次更新：" + x["updated"])
    if s["state"] != "complete":
        rows.append("请人工核对千牛页面")
    if x["note"]:
        rows.append("附言：" + x["note"])
    return "\n".join(rows)


def work_reminder_text(task):
    """Structured work reminder. Server and B independently render and verify."""
    x = task["work_reminder"]
    keys = {
        "slot",
        "date",
        "group",
        "formal",
        "revision",
        "is_test",
        "unmade_total",
        "cycle_made",
        "items",
    }
    bag = type(x) is dict and x.get("bag_silkscreen") is True
    printing = type(x) is dict and "qianniu_print" in x
    if printing:
        keys = {"qianniu_print", "group", "formal", "revision", "is_test", "note", "updated"}
    elif bag:
        keys.add("bag_silkscreen")
    check(type(x) is dict and set(x) == keys, "工作提醒结构不完整")
    check(task.get("kind") == "工作提醒" and task.get("items") == [], "工作提醒任务类型错误")
    check(type(task.get("ref")) is str and bool(re.fullmatch(r"[0-9]{4,10}", task["ref"])), "工作提醒编号无效")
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
    if printing:
        return print_text(x)
    slot = x["slot"]
    check(slot in REMINDER_SLOTS, "工作提醒时段无效")
    date = x["date"]
    check(type(date) is str and bool(re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", date)), "工作提醒日期无效")
    total, made = x["unmade_total"], x["cycle_made"]
    check(all(type(n) is int and 0 <= n <= 99999 for n in (total, made)), "工作提醒计数无效")
    items = x["items"]
    check(type(items) is list and len(items) <= min(15, total), "工作提醒清单条数超限")
    title = {"evening": "傍晚", "night": "晚间清单", "morning": "晨间排产"}[slot]
    suffix = "（试发）" if x["is_test"] else ""
    business = "提袋丝印" if bag else "UV"
    rows = [f"【{business}工单提醒 · {title}】{date}{suffix}"]
    if slot == "evening":
        check(not items, "傍晚提醒不含明细清单")
        if bag:
            rows.extend([
                f"当前累计未完成共 {total} 单（本轮已完成 {made} 单）。",
                "如有已做好的订单，麻烦及时在「肆计包装」小程序更新完成状态，辛苦啦！",
            ])
            return "\n".join(rows)
        rows.extend([
            f"当前累计未完成共 {total} 单（今日已完成 {made} 单）。",
            "1. 如有礼盒还未配送过去，请及时联系我们跟进；",
            "2. 如有已做好的订单，麻烦及时在「肆计包装」小程序更新完成状态，辛苦啦！",
        ])
    else:
        if slot == "night":
            rows.append(f"当前累计待制作共 {total} 单，以下为前 15 条未完成明细：" if total else
                        "当前暂无待制作未完成工单，辛苦啦！")
        else:
            status = f"当前累计还有 {total} 单未制作，前 15 条待制作明细：" if total else "当前暂无待制作积压单。"
            rows.append(f"早上好！上一轮共已完成 {made} 单，{status}")
        fields = {"customer", "color", "qty"} if bag else {"customer", "goods", "color", "qty"}
        for i, item in enumerate(items, 1):
            check(type(item) is dict and set(item) == fields, "提醒明细无效")
            customer = _reminder_field(item["customer"], 12)
            color = _reminder_field(item["color"], 12, True)
            qty = item["qty"]
            tag = f"（{color}）" if color else ""
            if bag:
                check(type(qty) is str and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{0,5}[1-9])?(?:[\u3400-\u9fff]{1,4}|[Pp][Cc][Ss]?)", qty), "数量无效")
                rows.append(f"{i}. {customer}{tag}×{qty}")
                continue
            goods = _reminder_field(item["goods"], 16)
            check(type(qty) is str and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{0,5}[1-9])?", qty), "数量无效")
            rows.append(f"{i}. {customer}｜{goods}{tag}×{qty}套")
        if total > len(items):
            rows.append(f"其余 {total - len(items)} 单请在「肆计包装」小程序查看")
        rows.append("")
        if slot == "night":
            rows.append("如有已完成制作的订单，记得及时去「肆计包装」小程序更新状态，感谢配合！")
        else:
            if bag and total:
                rows.append("请按排期安排提袋丝印，辛苦啦！")
            elif total:
                rows.append("请核对一下之前未送过去的礼盒是否已配送到位，如有送到请及时安排制作；")
            rows.append("做好后麻烦及时在「肆计包装」小程序更新完成状态！")
    return "\n".join(rows)


def channel_reply_text(task):
    """Validated Polaris Brain channel reply. Server and B independently verify."""
    x = task["channel_reply"]
    keys = {"group", "formal", "revision", "token", "reply", "denied"}
    check(type(x) is dict and set(x) == keys, "大脑回复结构不完整")
    check(task.get("kind") == "大脑回复" and task.get("items") == [], "大脑回复任务类型错误")
    check(type(task.get("ref")) is str and bool(re.fullmatch(r"[0-9]{4,10}", task["ref"])), "大脑回复编号无效")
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
    check(type(reply) is str and 1 <= utf16_len(reply) <= 500, "大脑回复为空或超长")
    check("\r" not in reply and "@" not in reply and "＠" not in reply, "大脑回复含受限字符")
    check(all(c == "\n" or c.isprintable() for c in reply), "大脑回复含不可打印字符")
    rows = reply.split("\n")
    if len(rows) == 1:
        check(1 <= utf16_len(rows[0]) <= 28 and rows[0] == rows[0].strip(), "单行大脑回复超过28字")
    else:
        check(all(1 <= utf16_len(r) <= 36 and r == r.strip() for r in rows), "大脑回复单行超过36字")
    return reply


WATCH_STATES = frozenset("""
    locked background missing minimized restoring multiple scale busy title layout scroll
    wecom_restore_failed composer_not_visible editor_clear_failed blocked waiting standby
""".split())


def watchdog_summary(state, code):
    if state == "failed":
        check(code in ("draft_ocr_mismatch", "send_failed", "unconfirmed", "editor_busy"))
        return "发送连续失败，请复核"
    check(state in WATCH_STATES and state == code)
    return "客户端持续停滞，请复核"


QIANNIU_TEXT = {
    "success": "淘宝有客户咨询 已经转入您的千牛",
    "unknown": "淘宝有客户咨询，转接失败或未确认，请手动接管",
}


def render(task):
    if "qianniu" in task:
        check(set(task) <= {"id", "config", "tag", "kind", "room", "ref", "origin",
                            "vendor", "text", "qianniu", "priority", "_retry"})
        check(type(task["room"]) is int and task["room"] == 4 and task["kind"] == "内部通知")
        event = task["qianniu"]
        check(type(event) is dict and set(event) == {"eventId", "result"})
        check(type(event["eventId"]) is str and re.fullmatch("[0-9a-f]{64}", event["eventId"])
              and type(event["result"]) is str and event["result"] in QIANNIU_TEXT)
        return QIANNIU_TEXT[event["result"]]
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
        check("receipt" not in task and "event" not in task and re.fullmatch("[0-9]{4,10}",task["ref"]))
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
    check(type(task["ref"]) is str and re.fullmatch("[0-9]{4,10}", task["ref"]))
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
        check(re.fullmatch("[0-9]{4,10}", task["original"]))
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
        check(len(body.split("\n")[-1]) <= len("备注：送至") + 16, "仓库与备注合计超过16字")
        check(len(msg) <= 100 and max(map(len, msg.split("\n"))) <= 32, "单行超过32字，请缩短备注或转人工")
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
    check(re.fullmatch(r"[0-9]{4,10}",task["ref"]) and re.fullmatch(r"[0-9]{4,10}",e["source"]))
    check(e["source"]!=task["ref"])
    check(re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?(?:"+"|".join(UNITS)+")",e["amount"]))
    a = "厂家：" + field(e["vendor"], 24) + "，送至" + field(e["warehouse"])
    b = "商品：" + field(e["title"]) + field(e["color"]) + e["amount"]
    rows = [EVENTS[e["type"]], a, b, "测试"+task["ref"]+"原单"+e["source"]+" "+e["time"]]
    if e["style"]=="商品优先":
        rows[1],rows[2]=b,a
    check(max(map(len,rows))<=32, "内部通知单行过长")
    return "\n".join(rows)
