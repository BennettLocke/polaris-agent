"""Local decision evidence only. The desktop can display a status, never an action."""
import re
import unicodedata

# Keep these compatible with the simulated policies in polaris/queue.py.
QUESTION=re.compile(r"有货|现货|库存|能否|能不能|怎么|请问|[吗呢？?]|在不在|多少|多久|什么时候|如何|可否|帮我查")
RISK=re.compile(r"成本|利润|底价|报价|最低|密码|密钥|绑定|订单|退款|投诉|地址|电话|修改|删除|发货|今天|交期|定制|多少钱|价格|转账|\d{7}")
AT=re.compile(r"(?:^|[\s,，。!！?？:：、])@\s*北极星(?=$|[\s,，。!！?？:：、])")
QUIET,WAIT,MENTION,DUE,ANSWERED,REVIEW,REVISIT,MANUAL=range(8)


def normalize(s):
    return unicodedata.normalize("NFKC",s or "").strip()


def staff_key(name):
    # A single line OCR can mistake middle dots for colons in parenthesized
    # role labels. Keep every character of the name and the external badge.
    parts=re.fullmatch(r"([^()]+)\(([^()]+)\)(@微信)?",normalize(name))
    if not parts:return normalize(name)
    base,role,suffix=parts.groups()
    role=re.sub(r"(?<=[\u3400-\u9fff])[:·](?=[\u3400-\u9fff])","·",role)
    return base+"("+role+")"+(suffix or "")


def mention(m):
    text=normalize(m.text)
    if m.kind!="TEXT" or m.direction!="INBOUND" or not text:return 0
    if any(t in text for t in ("「","」","“","”",'"',"引用","转发","回复@",">")):return 0
    if AT.search(text):return 1
    # AutoIM's bubble spacing may survive even if OCR omits the gap.
    if m.method=="AT_GAP" and re.match(r"^@北极星(?:请|那|麻烦|能|在|帮|有|你好|这|看|查|确认|[Ss][Jj][0-9]{3,6}(?![0-9]))",text):return 2
    if m.method=="AT_GAP" and re.fullmatch(
            r"@北极星[\u3400-\u9fff]{2,6}(?:半|[一二三四五六七八九十两0-9]{1,4})(?:斤|两|克)"
            r"[\u3400-\u9fff]{1,5}色(?:还有|有|库存|现货).{0,10}",text):return 2
    return 0


def advance(previous,items,now,minutes,staff=(),uncertain=False,tick=False):
    v=dict(previous or {"code":0,"deadline":0,"timeouts":0,"mentions":0,"human":0,
                        "right":0,"staff":0,"signal":0,"questions":0,"changed":0})
    def set_code(code,deadline=0):
        v.update(code=code,deadline=deadline,changed=now)
    if uncertain:
        set_code(REVIEW)
        return v
    for row in items:
        m=row.message
        outbound=m.direction=="OUTBOUND"
        suffix=getattr(row,"suffix","")
        actor=normalize(m.sender_name)+("@"+suffix if suffix else "")
        coworker=bool(actor) and any(staff_key(actor)==staff_key(n) for n in staff)
        if not outbound and coworker and (getattr(row,"source","")!="label" or getattr(row,"score",0)<.88):
            set_code(REVIEW)
            continue
        if outbound or coworker:
            v["human"]+=1
            v["right" if outbound else "staff"]+=1
            set_code(ANSWERED)
            continue
        if m.direction!="INBOUND":continue
        if getattr(m,"status","") in ("SKU_UNCERTAIN","OCR_PARTIAL"):
            set_code(REVIEW)
            continue
        if staff and not actor:
            set_code(REVIEW)
            continue
        if m.kind!="TEXT":continue
        text=normalize(m.text)
        at=mention(m)
        if at:
            v["mentions"]+=1
            v["signal"]=at
        elif "@" in text:
            if v["code"] in (MENTION,DUE):set_code(REVIEW)
            continue
        if RISK.search(text):
            set_code(MANUAL)
        elif v["code"]==MANUAL:
            continue
        elif at:
            set_code(MENTION)
        elif QUESTION.search(text) and v["code"] not in (WAIT,MENTION,DUE):
            v["questions"]+=1
            set_code(WAIT,now+60*minutes)
    # Apply all confirmed rows first. An answer received on the deadline wins.
    if tick and v["code"]==WAIT and now>=v["deadline"]:
        v["timeouts"]+=1
        set_code(DUE)
    return v


def snapshot(v,now,active):
    code=v.get("code",QUIET)
    left=max(0,v.get("deadline",0)-now)
    if not active and (code in (DUE,MENTION) or (code==WAIT and not left)):
        code=REVISIT
    return dict(judge=code,left=left,human=v.get("human",0),rightHits=v.get("right",0),
                staffHits=v.get("staff",0),atHits=v.get("mentions",0),atKind=v.get("signal",0),
                dueHits=v.get("timeouts",0),asks=v.get("questions",0))
