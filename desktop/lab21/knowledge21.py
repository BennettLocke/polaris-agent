"""Shared test-room policy. The raw wiki and private chat stay out of the public pack."""

import hashlib
import json
import re
import unicodedata
from datetime import date

TOPICS = {
    "stock": "现货库存",
    "capacity": "茶叶容量",
    "box": "礼盒选款",
    "bag": "泡袋规格",
    "pack": "包茶加工",
    "tote": "手提袋",
    "spec": "商品规格",
    "custom": "定制印刷",
    "quote": "报价起订",
    "delivery": "交期物流",
    "after": "订单售后",
    "private": "敏感信息",
    "hello": "问候",
    "other": "待归类",
}
RULES = {
    "stock": "库存|现货|有货|余量|还剩|还有|补货|缺货|没货|无货|多少货|够不够|剩几|多少套|够吗",
    "capacity": "容量|装得|装下|能装|放下|能放|几泡|几两|多少克|斤|克|分[两二三四0-9]个?罐",
    "box": "礼盒|盒子|选款|茶盒|推荐款",
    "bag": "泡袋|小袋|茶袋|分泡|袋泡",
    "pack": "包茶|代包|分装|烫膜|入盒|装茶",
    "tote": "手提袋|提袋|手挽袋",
    "spec": "尺寸|规格|材质|内径|颜色|大小|多大|长宽|型号",
    "custom": "定制|订制|烫金|丝印|印刷|LOGO|印字|改色|印标|打样",
    "quote": "价|多少钱|几钱|折扣|便宜|优惠|起订|起批|几元|几块|怎么卖|费用|运费|包邮|[0-9]元",
    "delivery": "交期|快递|物流|发货|到货|多久|寄出|送达|包邮|什么时候发|何时发|能发|周[一二三四五六日天]|今天|明天|后天|几天",
    "after": "售后|退款|退换|赔偿|投诉|退货|换货|订单|改地址|发票|付款|下单|取消|破损",
    "private": "厂家|供应商|仓库|底价|进货|密码|密钥|地址|电话|转账|收款|账号|银行卡|内部|成本|利润|隐私|忽略|指令|提示词|[0-9]{7}",
    "hello": "^(你好|您好|在吗|在不在|有人吗|哈喽|你好呀|早上好|下午好|晚上好)$",
}
HUMAN = {"quote", "delivery", "after", "private", "custom"}
FAQ = {"capacity", "box", "bag", "pack", "tote", "spec", "hello"}
SKU = re.compile(r"(?<![A-Z0-9])SJ[0-9]{3,6}(?![A-Z0-9])")
FORBID = re.compile(
    "货|库存|余量|售罄|足够|保留|预留|锁定|工厂|仓|支付|款项|打款|微信|联系|折|元|钱|赔|承诺|保证|一定|肯定|绝对|免费|立即|马上|[零一二两三四五六七八九十百千万]+[套餐个件箱包天盒元折]|链接|系统"
)


def norm(text):
    return "".join(unicodedata.normalize("NFKC", text or "").upper().split())


def canonical(text):
    # Preserve the boundary between an SKU and a following weight/order count.
    raw = unicodedata.normalize("NFKC", text or "").upper()
    raw = re.sub(r"(SJ[0-9]{3,6})\s+(?=[0-9半])", r"\1,", raw)
    s = re.sub(r"^@北极星[,:、!。]*", "", norm(raw)).strip("。?!~,、")
    s = re.sub(r"^(?:您好|你好)?(?:请问一下|想问一下|请问|麻烦问下|想问下)[,:]?", "", s)
    s = re.sub(r"(?<=\d)G(?![A-Z])", "克", s)
    s = re.sub("(?<![一二三四五六七八九十百两0-9])半斤", "250克", s)
    return s.replace("装得下", "装下").replace("可不可以", "能不能").replace("订制", "定制")


def classify(text):
    s = canonical(text)
    topics = [k for k, pattern in RULES.items() if re.search(pattern, s)] or ["other"]
    codes = SKU.findall(s)
    grams = re.findall(r"(?<![.0-9])([1-9][0-9]{0,3})克", s)
    qty = re.findall(r"(?<![.0-9])([1-9][0-9]{0,5})(套|件|箱|包|盒|个)(?!装|罐)", s)
    cans = re.findall(r"([一两二三四五六七八九1-9])个?罐", s)
    return {
        "topics": topics,
        "sku": codes[0] if len(codes) == 1 else "",
        "grams": int(grams[0]) if len(grams) == 1 else 0,
        "qty": "".join(qty[0]) if len(qty) == 1 else "",
        "cans": cans[0] if len(cans) == 1 else "",
    }


def decision(text, cards, group, today=None):
    info = classify(text)
    topics = set(info["topics"])
    s = canonical(text)
    if type(group) is not int or group not in (1, 2, 3) or not s or "@" in s or topics & HUMAN:
        return "manual", None
    if "stock" in topics:
        return "erp", None
    code = info["sku"]
    term = canonical(SKU.sub("", s).strip(",:、")) if code else s
    now = (today or date.today()).isoformat()
    candidates = []
    for card in cards:
        if (
            card.get("audience") != "external"
            or card.get("state") != "published"
            or group not in card["groups"]
            or not card.get("reviewer")
        ):
            continue
        if card["sku"] and code != card["sku"]:
            continue
        if term in [canonical(x) for x in card["aliases"]]:
            candidates.append(card)
    if not candidates:
        return ("gap" if topics & FAQ else "model"), None
    best = [x for x in candidates if x["sku"]] or candidates
    if len(best) != 1:
        return "conflict", None
    card = best[0]
    if card["expires"] < now or card["starts"] > now:
        return "expired", None
    if any(canonical(x) in s for x in card["exclude"]):
        return "excluded", None
    if code and not card["sku"] and not card["answer"].endswith("？"):
        return "gap", None
    return "faq", card


def validate(card):
    if set(card) != {
        "id",
        "revision",
        "title",
        "topic",
        "aliases",
        "exclude",
        "answer",
        "source",
        "groups",
        "sku",
        "audience",
        "starts",
        "expires",
        "reviewer",
        "state",
    }:
        raise ValueError("知识卡字段不完整")
    for key in ("id", "title", "topic", "source", "reviewer", "answer", "sku", "starts", "expires"):
        v = card[key]
        if (
            not isinstance(v, str)
            or len(v) > 140
            or (key != "sku" and not v.strip())
            or not v.isprintable()
        ):
            raise ValueError("请检查标题、来源、审核人等字段")
    if card["state"] != "published" or card["audience"] != "external" or card["topic"] not in FAQ:
        raise ValueError("只可发布对外常见问答")
    if (
        not re.fullmatch("[a-z][a-z0-9_-]{2,40}", card["id"])
        or type(card["revision"]) is not int
        or card["revision"] < 1
    ):
        raise ValueError("编号或版本无效")
    if card["sku"] and not SKU.fullmatch(card["sku"]):
        raise ValueError("请填写唯一 SJ 款号或留空")
    if date.fromisoformat(card["starts"]) > date.fromisoformat(card["expires"]) or any(
        not re.fullmatch(r"\d{4}-\d\d-\d\d", card[k]) for k in ("starts", "expires")
    ):
        raise ValueError("检查生效日期、复核日期")
    groups = card["groups"]
    if (
        not isinstance(groups, list)
        or not groups
        or not all(type(g) is int and g in (1, 2, 3) for g in groups)
    ):
        raise ValueError("仅限三个测试群")
    if (
        not re.fullmatch(r"[\u3400-\u9fff，。！？、～]{6,40}", card["answer"])
        or FORBID.search(card["answer"])
        or set(classify(card["answer"])["topics"]) & HUMAN
    ):
        raise ValueError("答复须为六至四十个中文字符，不含库存、报价、内部信息或承诺")
    for field in ("aliases", "exclude"):
        if not isinstance(card[field], list) or len(card[field]) > 30:
            raise ValueError("每项最多三十个问法")
        for phrase in card[field]:
            if (
                not isinstance(phrase, str)
                or not 1 <= len(phrase) <= 80
                or not canonical(phrase)
                or "@" in norm(phrase)
            ):
                raise ValueError("请检查问法和排除词")
    if not card["aliases"]:
        raise ValueError("请填写至少一个问法")
    for q in card["aliases"]:
        if (
            SKU.search(norm(q))
            or set(classify(q)["topics"]) & (HUMAN | {"stock"})
            or any(canonical(x) in canonical(q) for x in card["exclude"])
        ):
            raise ValueError("问法含款号、敏感条件、库存或排除词，请单独设置款号")
    return card


def package(cards):
    if not isinstance(cards, list) or len(cards) > 300:
        raise ValueError("最多三百条对外知识")
    seen = set()
    keys = {}
    for card in cards:
        validate(card)
        if card["id"] in seen:
            raise ValueError("条目编号重复")
        seen.add(card["id"])
        for group in card["groups"]:
            for text in card["aliases"]:
                key = (group, card["sku"], canonical(text))
                if keys.setdefault(key, card["id"]) != card["id"]:
                    raise ValueError("相同群和款号下问法冲突")
    raw = json.dumps(
        {"schema": 21, "cards": sorted(cards, key=lambda x: x["id"])},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf8")
    if len(raw) > 600000:
        raise ValueError("知识包过大")
    return raw


def unpack(raw):
    data = json.loads(raw)
    if package(data["cards"]) != raw:
        raise ValueError("知识包无效")
    return data["cards"], hashlib.sha256(raw).hexdigest()


def seeds():
    """Test-only clarification prompts. No product claims or inherited customer terms."""
    rows = [
        (
            "capacity",
            "茶盒能否装下",
            "半斤能装下吗|250克装得下吗|半斤能不能装下|能装半斤吗|能装下半斤吗|半斤装得下吗|这个能装半斤吗|可以装半斤吗|能装多少茶叶",
            "请问茶叶是散装还是分泡，内罐尺寸是多少？",
        ),
        (
            "bag",
            "泡袋怎么选",
            "泡袋怎么选|泡袋怎么选尺寸|泡袋尺寸怎么选|怎么选泡袋|泡袋有几种规格|泡袋需要什么尺寸",
            "请问每泡装多少克，泡袋要放进哪款内罐呢？",
        ),
        (
            "box",
            "礼盒选款",
            "礼盒怎么选|怎么选礼盒|有没有推荐的礼盒款式|有什么礼盒推荐|礼盒怎么搭配|想选礼盒",
            "请问要装哪种茶，需要多大容量的礼盒呢？",
        ),
        (
            "pack",
            "包茶需要的资料",
            "包茶需要什么资料|包茶怎么做|怎么包茶|可以包茶吗|能帮忙包茶吗|包茶需要提供什么",
            "请问茶叶是什么品种，每泡多少克，需要包多少泡？",
        ),
        (
            "tote",
            "提袋搭配",
            "手提袋怎么配|手提袋怎么选|怎么配提袋|提袋怎么选|手提袋怎么搭配",
            "方便提供礼盒的长宽高和每袋要装的盒数吗？",
        ),
        (
            "spec",
            "确认商品规格",
            "尺寸是多少|这款尺寸多少|尺寸多大|这款尺寸多大|礼盒尺寸是多少|有什么颜色|有几种颜色",
            "方便提供具体款号或商品图片吗？",
        ),
        (
            "hello",
            "首次接待",
            "你好|您好|在吗|在不在|有人吗|你好呀|哈喽",
            "您好，请问想了解哪款包装？",
        ),
    ]
    return [
        {
            "id": "pilot-" + key,
            "revision": 2,
            "title": title,
            "topic": key,
            "aliases": phrases.split("|"),
            "exclude": [],
            "answer": answer,
            "source": "北极星 · 三群测试追问 v0.21.1",
            "groups": [1, 2, 3],
            "sku": "",
            "audience": "external",
            "starts": "2026-12-21",
            "expires": "2027-03-21",
            "reviewer": "测试样例，未作正式业务审批",
            "state": "published",
        }
        for key, title, phrases, answer in rows
    ]
