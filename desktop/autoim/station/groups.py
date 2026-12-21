"""Immutable group slots and local archive queries. No WeCom interaction."""
from pathlib import Path
import sqlite3
import hashlib
import time
import unicodedata
from contextlib import closing
import watch as w


class Registry:
    def __init__(self,names=w.GROUPS,enabled=(1,2)):
        if not 2<=len(names)<=9 or tuple(names[:2])!=w.GROUPS:raise ValueError("reserved slots")
        self.names=tuple(names)
        self.visits={}
        self.current=0
        self.turn=0
        self.priority=0
        self.staff={}
        self.keys=[]
        for name in names:
            key=w.clean(name)
            if (not 2<=len(key)<=16 or name!=key or "..." in key or
                any(unicodedata.category(c)[0]=="C" for c in name) or key in self.keys):
                raise ValueError("ambiguous name")
            self.keys.append(key)
        self.enabled=tuple(enabled)
        if (len(set(enabled))!=len(enabled) or not enabled or
            any(type(n)!=int or not 1<=n<=len(names) for n in enabled)):
            raise ValueError("invalid selection")

    @classmethod
    def load(cls,root):
        from integrated import unseal
        p=Path(root)/"groups.dat"
        if not p.exists():return cls()
        config=unseal(p.read_bytes())
        r=cls(config["names"],config["enabled"])
        staff=config.get("staff") or [[] for _ in r.names]
        if not isinstance(staff,list) or len(staff)!=len(r.names):raise ValueError("staff")
        for g,names in enumerate(staff,1):
            if not isinstance(names,list) or len(names)>24:raise ValueError("staff")
            if any(not isinstance(s,str) or not s or len(s)>48 for s in names):raise ValueError("name")
            r.staff[g]=tuple(unicodedata.normalize("NFKC",s).strip() for s in names)
        return r

    def path(self,root,g):
        if type(g)!=int or not 1<=g<=len(self.names):raise ValueError("group")
        if g<=2:return Path(root)/("test-group-%d.sqlite3"%g)
        key=hashlib.sha256(self.keys[g-1].encode("utf8")).hexdigest()[:32]
        return Path(root)/("group-%d-%s.sqlite3"%(g,key))

    def find(self,text,score):
        key=unicodedata.normalize("NFKC",text).strip()
        if score<.85 or key not in self.keys:return 0
        g=self.keys.index(key)+1
        return g if g in self.enabled else 0

    def target(self,active,found,dots=()):
        """Only choose unique visible targets. Age outranks repeatedly busy rooms."""
        self.priority=0
        if active not in self.enabled:return 0,0
        if active!=self.current:
            self.current=active
            self.turn+=1
            self.visits[active]=self.turn
        options=[]
        for delta in range(1,len(self.names)):
            g=(active-1+delta)%len(self.names)+1
            hits=[y for n,y in found if n==g]
            if g in self.enabled and len(hits)==1:options.append((g,hits[0]))
        if not options:return 0,0
        age=lambda pair:self.turn-self.visits.get(pair[0],0)
        oldest=max(options,key=age)
        if age(oldest)>len(self.enabled):return oldest
        unread=[pair for pair in options if pair[0] in dots]
        if unread:
            target=max(unread,key=age)
            self.priority=target[0]
            return target
        return options[0]


KIND={"TEXT":"文字","IMAGE":"图片","IMAGE_CANDIDATE":"疑似图片",
      "COMPLEX_CANDIDATE":"引用或卡片","FILE":"文件","FILE_CANDIDATE":"文件候选"}
STATE={"base":"基线","append":"新增","possible":"待核对","reframe":"布局变化",
       "backfill":"上屏补读","gap":"中断快照","resume":"恢复"}


def archive(root,registry,g,query,page,mode=0):
    """Page through individual sealed observations. No writes or plaintext indexes."""
    from integrated import unseal
    path=registry.path(root,g)
    if type(page)!=int or page<0 or not 0<=mode<=4 or len(query)>80:raise ValueError("query")
    query=w.clean(query).casefold()
    result=dict(text="",more=False,total=0,pending=0,holes=0,fixed=0,group=g,page=page)
    if not path.exists():return result
    now=int(time.time())
    limit=12
    lines=[]
    skip=page*limit
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=4)) as db:
        row=db.execute("SELECT body FROM checkpoint WHERE id=1").fetchone()
        if row:
            cache=unseal(row[0])["groups"].get(str(g),{})
            if cache.get("time",0)>now-7*86400:
                for field in ("total","pending","holes","fixed"):result[field]=cache.get(field,0)
        for (raw,) in db.execute("SELECT body FROM history WHERE expires>? ORDER BY id DESC",(now,)):
            entry=unseal(raw)
            if entry["group"]!=g:raise ValueError("wrong archive")
            state=entry["state"]
            if mode and state!=("","append","possible","gap","backfill")[mode]:continue
            t=time.strftime("%m-%d %H:%M:%S",time.localtime(entry["time"]))
            for msg in reversed(entry["content"]):
                inbound=msg.get("direction")=="INBOUND"
                sender=(msg.get("name") or "昵称未识别") if inbound else "本机账号"
                if inbound and msg.get("sender_suffix"):sender+=" @"+msg["sender_suffix"]
                body=msg.get("text") or msg.get("file_name") or ""
                if msg.get("file_size"):body+="  "+msg["file_size"]
                if query and not any(query in w.clean(x).casefold() for x in (sender,body)):continue
                if skip:
                    skip-=1
                    continue
                if len(lines)==limit:
                    result["more"]=True
                    break
                kind=KIND.get(msg.get("kind"),"其他")
                heading="  ·  ".join([t,STATE[state],sender,kind])
                lines.append(heading+"\r\n"+body.replace("\r\n","\n").replace("\n","\r\n"))
            if result["more"]:break
    result["fixedCount"]=result["fixed"]
    result["text"]="\r\n\r\n".join(lines)
    return result
