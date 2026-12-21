"""Local-only ledger for the Polaris employee desktop."""
from pathlib import Path
import sys
import os
import json
import time
import hashlib
import ctypes
import secrets
import unicodedata

sys.path.insert(0,str(Path(__file__).resolve().parent))
# Start the optional, fixed-protocol relay separately from offline capture.
# Archive access and ordinary observation never launch it.
link_to_preview=None
if __name__=="__main__" and len(sys.argv)==1 and os.environ.get("POLARIS_PREVIEW")=="1":
    from preview_link import connect
    link_to_preview=connect()

import watch as w
import adaptive
from rehearsal import Session
from advice import advance,snapshot,WAIT,ANSWERED,REVIEW,QUESTION,MENTION,staff_key,mention,RISK
from groups import Registry,archive
from continuity import link,common_suffix,bridge_end,recover_link,close_line
from autoim_parts import _text_key

RETENTION=7*86400
NO_MATCH,TAIL_ONLY,FULL_PAGE=range(3)
import sqlite3
from contextlib import closing


def protect(raw, decrypt=False):
    # Follow the same current-user DPAPI convention as polaris.cloud.protected.
    class Blob(ctypes.Structure):
        _fields_=[("length",ctypes.c_uint32),("data",ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    src,dst=Blob(len(raw),ctypes.addressof(buf)),Blob()
    dll=ctypes.windll.crypt32
    op=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    if not op(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError("Current user cannot access the checkpoint")
    try:
        return ctypes.string_at(dst.data,dst.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


def stamp(text):
    return unicodedata.normalize("NFKC",text).strip()


def freeze(obj):
    return protect(json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf8"))


def unseal(blob):
    return json.loads(protect(blob,True))


def content(item):
    m=item.message
    f=getattr(m,"file",None)
    return dict(name=m.sender_name,sender_source=getattr(item,"source","legacy"),
                sender_suffix=getattr(item,"suffix",""),sender_score=getattr(item,"score",0),
                direction=m.direction,text=m.text,kind=m.kind,
                visible_time=getattr(m,"time_evidence",""),file_name=getattr(f,"file_name",None),
                file_size=getattr(f,"file_size_text",None),method=m.method,
                confidence=[round(s.score,3) for s in getattr(m,"ocr_spans",())],
                status=getattr(m,"status",""),sender_verified=False,mention_verified=False)


class Ledger:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.last_clean=0
        self.minutes=5
        self.staff=()
        self.data={"schema":1,"salt":secrets.token_hex(32),"groups":{}}
        self.events=[]
        self.count=0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY, body BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, expires INTEGER, body BLOB NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS retention ON history(expires)")
            prev=db.execute("SELECT body FROM checkpoint WHERE id=1").fetchone()
            if prev:
                self.data=unseal(prev[0])
                if self.data["schema"]!=1:
                    raise ValueError("Unknown checkpoint")
            self.events=[unseal(row[0]) for row in db.execute(
                "SELECT body FROM history ORDER BY id DESC LIMIT 40")][::-1]
            self.count=db.execute("SELECT COUNT(*) FROM history").fetchone()[0]
        self.key=bytes.fromhex(self.data["salt"])
        self.restoring=set(self.data["groups"])

    def save(self,entry,now):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM history WHERE expires<=?",(now,))
            if entry:
                db.execute("INSERT INTO history(expires,body) VALUES(?,?)",
                           (now+RETENTION,freeze(entry)))
            db.execute("INSERT OR REPLACE INTO checkpoint(id,body) VALUES(1,?)",(freeze(self.data),))
            self.count=db.execute("SELECT COUNT(*) FROM history").fetchone()[0]
        if entry:
            self.events=(self.events+[entry])[-40:]

    def expire(self,now):
        if now-self.last_clean<60:
            return False
        self.last_clean=now
        limit=now-RETENTION
        self.events=[x for x in self.events if x["time"]>limit]
        self.data["groups"]={k:v for k,v in self.data["groups"].items() if v["time"]>limit}
        self.restoring.intersection_update(self.data["groups"])
        for g,cache in self.data.get("backfill",{}).items():
            self.data["backfill"][g]={tag:t for tag,t in cache.items() if t>limit}
        return True

    def tag(self,*fields):
        raw=json.dumps(fields,ensure_ascii=False,separators=(",",":")).encode()
        return hashlib.blake2s(raw,key=self.key,digest_size=16).hexdigest()

    def signature(self,g,row):
        m=row.message
        sender=self.tag(g,"name",stamp(m.sender_name)) if m.sender_name else ""
        content=_text_key(m.text)
        image=row.media_pixels
        if image is not None:
            content=self.tag((image//16).tobytes().hex())
        return [self.tag(g,m.direction,m.kind,content),sender]

    def long_texts(self,g,items):
        # Transient index of previously sealed long messages only, no extra text column.
        index={}
        def remember(row):
            if row.get("kind")!="TEXT":return
            body=_text_key(row.get("text") or "")
            if 80<=len(body)<=3000:
                index[self.tag(g,row["direction"],"TEXT",body)]="".join(body.split())
        for entry in self.events[-20:]:
            if entry["group"]==g:
                for row in entry["content"]:remember(row)
        for x in items:remember(content(x))
        return index

    def preview_pair(self,g,items,audit):
        """Prove the last two visible questions without promoting any archived row."""
        from types import SimpleNamespace
        ctx=self.data["groups"].get(str(g),{})
        def stop(stage):
            audit["pairStage"]=stage
            return []
        if str(g) in self.restoring or ctx.get("advice",{}).get("code")!=REVIEW:return stop(1)
        events=[e for e in reversed(self.events) if e["group"]==g and e["state"] not in ("resume","backfill")]
        if len(events)<2 or [e["state"] for e in events[:2]]!=["gap","append"]:return stop(2)
        gap,origin=events[:2]
        if not (0<=gap["time"]-origin["time"]<=300 and 0<=time.time()-gap["time"]<1800):
            return stop(3)
        before=ctx.get("bridge",[])
        after=ctx.get("ids",[])
        n=len(after)-1
        if (not origin["content"] or not 5<=n<=len(before) or
                len(items)!=len(after) or len(gap["content"])!=len(after)):
            return stop(4)
        # Only ONE extra bubble after a strong ordered overlap. The last
        # anchor may be a repeated question, so also require distinct older ones.
        anchors=list(zip(before[-n:-1],after[:n-1]))
        # These older rows establish alignment only. None provides identity
        # or product context. A clipped name at the top can change on scroll.
        nearby=anchors[-6:]
        hits={tuple(a) for a,b in nearby if a==b}
        audit["pairAnchors"]=len(hits)
        audit["pairBodyDrift"]=sum(a[0]!=b[0] for a,b in nearby)
        audit["pairNameDrift"]=sum(a[1]!=b[1] for a,b in nearby)
        if (len(hits)<3 or sum(a==b for a,b in nearby)<4 or
                sum(a!=b for a,b in anchors)>2):
            return stop(5)
        first=origin["content"][-1]
        pair=gap["content"][-2:]
        visible=[content(x) for x in items[-2:]]
        def identity(row):
            return (stamp(row.get("name") or ""),row.get("sender_suffix",""))
        name,suffix=identity(first)
        actor=staff_key(name+("@"+suffix if suffix else ""))
        if not name or actor in {staff_key(x) for x in self.staff}:return stop(6)
        for row in [first,*pair,*visible]:
            if (identity(row)!=(name,suffix) or row.get("sender_source")!="label"
                    or row.get("sender_score",0)<.88):return stop(7)
            if (row.get("status") in ("OCR_PARTIAL","SKU_UNCERTAIN")
                    or not mention(SimpleNamespace(**row)) or RISK.search(row["text"])):return stop(8)
        def body(row):
            return _text_key(row["text"]).replace("@北极星 ","@北极星",1)
        if (body(first)!=body(pair[0]) or body(first)==body(pair[1]) or
                list(map(body,pair))!=list(map(body,visible))):return stop(9)
        # No approximate matching of product digits or of the previous sender.
        if (before[-1][1]!=self.tag(g,"name",name) or
                before[-1][0] not in {self.tag(g,"INBOUND","TEXT",t) for t in
                    (body(first),body(first).replace("@北极星","@北极星 ",1))}):return stop(10)
        audit["pairStage"]=11
        return pair

    def same_mention(self,g,old,seq,items,repair=False):
        """Prove an already counted @ survived a highlight/spacing change."""
        if not (len(old)==len(seq)==len(items)>=3 and old[:-1]==seq[:-1]
                and len({a[0] for a in old[:-1]})>=2):return 0
        last=items[-1]
        m=last.message
        if (m.direction!="INBOUND" or m.kind!="TEXT" or
                getattr(m,'status','') in ('SKU_UNCERTAIN','OCR_PARTIAL')):return 0
        if old[-1][1] and old[-1][1]!=seq[-1][1]:return 0
        suffix=getattr(last,"suffix","")
        actor=staff_key((m.sender_name or "")+("@"+suffix if suffix else ""))
        if self.staff and (not actor or actor in {staff_key(x) for x in self.staff}):return 0
        prior=[e for e in reversed(self.events) if e['group']==g and e['state'] not in ("backfill","resume")]
        if repair:
            if not prior or prior[0]["state"]!="gap":return 0
            prior=prior[1:]
        if not prior or prior[0]["state"]!="append" or not prior[0]["content"]:return 0
        origin=prior[0]["content"][-1]
        if origin["kind"]!="TEXT" or origin["direction"]!="INBOUND":return 0
        original=_text_key(origin.get("text") or "")
        if old[-1][0]!=self.tag(g,"INBOUND","TEXT",original):return 0
        if origin.get("name") and origin.get("sender_suffix","")!=suffix:return 0
        if not (original.startswith("@北极星") and w.clean(original)==w.clean(m.text)):return 0
        from types import SimpleNamespace
        if not mention(SimpleNamespace(**origin)) or not mention(m):return 0
        if RISK.search(original) or RISK.search(m.text):return 0
        return prior[0]['time']

    def handled_evidence(self,g,old,seq,items,repair=False):
        """An unchanged outgoing tail may keep its status, never trigger a reply."""
        if not (len(old)==len(seq)==len(items)>=5 and old[-1]==seq[-1]):return NO_MATCH
        last=items[-1].message
        if (last.direction!="OUTBOUND" or not (last.text or "").strip() or
            any(x.message.kind!="TEXT" for x in items)):return NO_MATCH
        if sum(a[0]==old[-1][0] for a in old)!=1:return NO_MATCH
        # Require an actual confirmed live event, not a baseline or backfill.
        events=[e for e in reversed(self.events) if e["group"]==g and e["state"] not in ("backfill","resume")]
        if repair:
            if not events or events[0]["state"]!="gap":return NO_MATCH
            events=events[1:]
        if not events or events[0]["state"]!="append" or not events[0]["content"]:return NO_MATCH
        end=events[0]["content"][-1]
        if (end.get("direction")!="OUTBOUND" or end.get("kind")!="TEXT" or
                _text_key(end.get("text") or "")!=_text_key(last.text)):return NO_MATCH
        gains=sum(not a[1] and bool(b[1]) for a,b in zip(old,seq))
        if gains>2 or any(a[1] and a[1]!=b[1] for a,b in zip(old,seq)):return NO_MATCH
        if len({a[0] for a,b in zip(old,seq) if a[0]==b[0]})<3:return NO_MATCH
        # The highlighted mention can be read with or without a separator.
        # Match only the same underlying words and direction. All other short
        # text, including digits and punctuation, must match exactly.
        aliases={}
        directions={}
        prior_questions=set()
        for entry in events[:20]:
            for rec in entry["content"]:
                if rec.get("kind")!="TEXT":continue
                text=_text_key(rec.get("text") or "")
                token=self.tag(g,rec["direction"],"TEXT",text)
                directions[token]=rec["direction"]
                if (entry["state"]=="append" and rec["direction"]=="INBOUND"
                        and (text.startswith("@北极星") or QUESTION.search(text))):
                    prior_questions.add(token)
                if rec["direction"]=="INBOUND" and text.startswith("@北极星"):
                    aliases[token]=text[len("@北极星"):].lstrip()
        prose=self.long_texts(g,items)
        # Matching a previous request and the unique confirmed answer can
        # preserve the human status. A different body still leaves a gap.
        exact=[a[0] for a,b in zip(old,seq) if a[0]==b[0]]
        tail=(TAIL_ONLY if len(exact)==len(seq)-1 and prior_questions.intersection(exact)
              else NO_MATCH)
        drift=0
        for a,b,row in zip(old,seq,items):
            if a[0]==b[0]:continue
            m=row.message
            body=_text_key(m.text or "")
            if (m.kind=="TEXT" and m.direction=="INBOUND" and body.startswith("@北极星")
                    and aliases.get(a[0])==body[len("@北极星"):].lstrip()):continue
            if (directions.get(a[0])==m.direction and a[0] in prose and b[0] in prose
                    and close_line(prose[a[0]],prose[b[0]])):
                drift+=1
                continue
            return tail
        return FULL_PAGE if drift<=1 else NO_MATCH

    def backfill(self,g,items):
        self.repair=0
        self.backskip=0
        if not items or g not in range(1,10):return 0
        now=int(time.time())
        self.expire(now)
        key=str(g)
        ctx=self.data["groups"].get(key,{})
        ids=[self.signature(g,row) for row in items]
        prior=ctx.get("prefix",[])
        known=common_suffix(prior,ids)
        # Attempt repair only when the original gap is still at the same viewport.
        # Never assign historical rows to the real-time arrival counter.
        bridge=ctx.get("bridge",[])
        end=bridge_end(bridge,ids,ctx.get("ids",[])) if bridge else 0
        start,stop=0,len(items)-known
        if end:
            start=min(end,len(ids))
            stop=len(ids)
            self.repair=len(ids)+len(ctx["ids"])-end
            ctx["pending"]=ctx.get("pending",0)+self.repair
            ctx["fixed"]=ctx.get("fixed",0)+1
            ctx["holes"]=max(0,ctx.get("holes",0)-1)
            ctx.pop("bridge",None)
        # Anchor each occurrence to the context on its right, not a global text set.
        cache=self.data.setdefault("backfill",{})
        past={tag:t for tag,t in cache.get(key,{}).items() if t>now-RETENTION}
        kept=[]
        occurrences={}
        for i,(body,sender) in enumerate(ids):
            pair=(body,sender)
            occurrences[pair]=occurrences.get(pair,0)+1
            legacy=self.tag("prior",g,body,sender,occurrences[pair])
            suffix=(ids[i+1:]+ctx.get("ids",[]))[:4]
            tag=self.tag("above",g,body,sender,suffix,len(ids)-i)
            if i>=start and i<stop and tag not in past and legacy not in past:
                kept.append(content(items[i]))
            past.setdefault(tag,now)
            past.pop(legacy,None)
        self.backskip=len(items)-len(kept)
        if ctx and (end or not prior or known==min(len(prior),len(ids))):
            if len(ids)>=len(prior) or end:ctx["prefix"]=ids[-100:]
        if not kept and not end and cache.get(key)==past:return 0
        cache[key]=dict(list(past.items())[-300:])
        entry=None
        if kept or end:
            entry=dict(time=now,state="backfill",group=g,n=len(kept),content=kept,
                       repaired=bool(end),review=self.repair)
        self.save(entry,now)
        return len(kept)

    def latest(self,group_id):
        rows=[]
        for e in reversed(self.events):
            if e["group"]!=group_id:
                continue
            fmt=time.strftime("%m-%d %H:%M:%S",time.localtime(e["time"]))
            labels={"base":"基线","append":"尾部新增","possible":"待核对","reframe":"布局重建","gap":"衔接中断","resume":"恢复","backfill":"上屏补读"}
            line=fmt+"  "+labels[e["state"]]+"  "+str(e["n"])+" 条"
            if e.get("repaired"):line+=" · 已找回衔接，待核对 "+str(e["review"])+" 条"
            for msg in e.get("content",[]):
                side="收" if msg["direction"]=="INBOUND" else "发"
                kind=msg["kind"]
                title=msg["name"] or ("昵称未识别" if side=="收" else "右侧")
                body=msg["text"] or {"IMAGE":"[图片]","IMAGE_CANDIDATE":"[疑似图片]"}.get(kind,"[卡片]")
                line+="\r\n"+side+" · "+title+"  "+body
                if msg.get("file_size"):
                    line+="  "+msg["file_size"]
            rows.append(line)
            if len(rows)>=20:
                break
        return "\r\n".join(rows)[:24000]

    def accept(self,g,items,state,now=None,layout=None,marks=None):
        now=int(time.time() if now is None else now)
        dirty=self.expire(now)
        entry=None
        groups=self.data["groups"]
        key=str(g)
        seq=[self.signature(g,x) for x in items] if g in range(1,10) else []
        prev=groups.get(key,{})
        before=prev.get("ids",[])
        restored=int(bool(before) and key in self.restoring and state not in ("scroll","idle","error") and bool(seq))
        people=len({s[1] for s in seq if s[1]})
        fresh=possible=gap=linked=visual=repeat=reviewed=0
        audit={}
        event=None
        rows=[]
        if seq and state not in ("scroll","error","idle"):
            self.restoring.discard(key)
            positions=[[x.message.box.top,x.message.box.height,x.message.box.left] for x in items]
            pairs=[p if isinstance(p,tuple) else (p,"") for p in marks or []]
            glyphs=[self.tag(g,"bubble",x.message.direction,x.message.kind,p) if p else ""
                    for x,(p,_) in zip(items,pairs)]
            labels=[self.tag(g,"label",s) if s else "" for _,s in pairs]
            sameview=bool(layout and prev.get("layout")==layout)
            if layout and prev.get("layout") and not sameview:state="reframe"
            ctx=dict(prev)
            prefix=prev.get("prefix",[])
            repaired_answer=False
            recovered_at=0
            same_at=(sameview and state!="reframe" and before!=seq
                     and prev.get("advice",{}).get("code")==MENTION
                     and self.same_mention(g,before,seq,items))
            evidence=NO_MATCH
            if (sameview and state!="reframe" and before!=seq
                    and prev.get("advice",{}).get("code")==ANSWERED):
                evidence=self.handled_evidence(g,before,seq,items)
            if restored and ctx.get("bridge") and ctx.get("holes",0):
                bridge=ctx["bridge"]
                # Numeric evidence only. No text, names or fingerprints leave the ledger.
                audit=dict(checkOld=len(bridge),checkCurrent=len(before),
                           checkBody=sum(a[0]==b[0] for a,b in zip(bridge,before)),
                           checkGains=sum(not a[1] and bool(b[1]) for a,b in zip(bridge,before)),
                           checkConflict=sum(bool(a[1]) and a[1]!=b[1] for a,b in zip(bridge,before)),
                           checkTail=int(bridge[-1:]==before[-1:]))
                last_advice=prev.get("advice",{})
                repair=NO_MATCH
                if (sameview and before==seq and last_advice.get("code")==REVIEW
                        and last_advice.get("right",0)>0):
                    repair=self.handled_evidence(g,bridge,seq,items,repair=True)
                if (sameview and before==seq and last_advice.get("code")==REVIEW
                        and last_advice.get("mentions",0)>0):
                    recovered_at=self.same_mention(g,bridge,seq,items,repair=True)
                size=recover_link(bridge,before,self.long_texts(g,items)) if not (repair or recovered_at) else 0
                if recovered_at:
                    ctx["advice"]=dict(last_advice,code=MENTION,deadline=0,changed=recovered_at)
                    audit["atRechecked"]=1
                if repair:
                    ctx["advice"]=dict(last_advice,code=ANSWERED,deadline=0,changed=now)
                    audit["tailConfirmed"]=1
                repaired_answer=repair==FULL_PAGE
                if repaired_answer or recovered_at:
                    ctx["fixed"]=ctx.get("fixed",0)+1
                    ctx["holes"]-=1
                    ctx.pop("bridge")
                elif size:
                    reviewed=len(before)-size
                    ctx["fixed"]=ctx.get("fixed",0)+1
                    ctx["holes"]-=1
                    ctx.pop("bridge")
                    prefix=bridge[:-size]
            if not before:
                event="base"
                rows=items
            elif before==seq or (restored and sameview and len(before)==len(seq)
                                 and glyphs and all(glyphs) and glyphs==prev.get("marks")
                                 and positions==prev.get("positions") and labels==prev.get("labels")):
                linked=repeat=len(seq)
                if restored:event="resume"
            elif same_at or evidence==FULL_PAGE:
                linked=repeat=len(seq)
                if restored:event="resume"
            elif state=="reframe":
                ctx.pop("bridge",None)
                event="reframe"
                overlap=common_suffix(before,seq)
                rows=items[:len(seq)-overlap]
                prefix=[]
                if overlap==len(seq):prefix=before[:-overlap]
                # A shrink may reveal no new rows. Retain the layout event only.
            else:
                prose=self.long_texts(g,items)
                match=link(prev,seq,positions,glyphs,state,prose,labels,restored)
                # The previous @ may lose its highlighting and space on arrival.
                # Only relax that anchor after proving the same confirmed message.
                if (not match.count and sameview and not restored and state!="reframe"
                        and prev.get('advice',{}).get('code')==MENTION):
                    for n in range(min(len(before),len(seq)-1),2,-1):
                        if not self.same_mention(g,before[-n:],seq[:n],items[:n]):continue
                        aligned=dict(prev,ids=before[:-1]+[seq[n-1]])
                        trial=link(aligned,seq,positions,glyphs,state,prose,labels,False)
                        if trial.count==n and trial.firm:match=trial
                        break
                linked=match.count
                visual=match.visual
                if not linked:
                    event="gap"
                    gap=1
                    prefix=[]
                    ctx["bridge"]=before[-100:]
                    rows=items
                else:
                    repeat=linked
                    if linked!=len(before) or linked!=len(seq):ctx.pop("bridge",None)
                    prefix=(prefix+before[:-linked])[-100:]
                    if linked<len(seq):
                        rows=items[linked:]
                        if not restored and match.firm and (sameview or state=="append"):
                            fresh=len(rows)
                            event="append"
                        else:
                            possible=len(rows)
                            event="possible"
            if reviewed and not event:event="resume"
            ctx.update(ids=seq,prefix=prefix,positions=positions,marks=glyphs,labels=labels,
                       total=prev.get("total",0)+fresh,pending=prev.get("pending",0)+possible+reviewed,
                       holes=ctx.get("holes",0)+gap)
            if layout:ctx["layout"]=layout
            if event:
                ctx["time"]=now
                entry=dict(time=now,state=event,group=g,n=len(seq) if event=="resume" else len(rows),
                           content=[content(x) for x in rows],anchors=linked,repaired=bool(reviewed or repaired_answer or recovered_at),review=reviewed,
                           rechecked_mention=recovered_at)
            # Decision and checkpoint are one encrypted transaction. Only live,
            # confirmed arrivals can open or close a group clock.
            uncertain=bool(gap or possible or event=="reframe" or reviewed)
            if gap and evidence==TAIL_ONLY and not reviewed:
                # Keep the prior answer without crediting a second human event.
                audit["tailConfirmed"]=1
            elif fresh or uncertain or (state=="same" and prev.get("advice",{}).get("code")==WAIT):
                ctx["advice"]=advance(prev.get("advice"),rows if fresh else [],now,self.minutes,
                                      self.staff,uncertain,tick=(state=="same"))
            if ctx!=prev or event:
                groups[key]=ctx
                dirty=True
        if (state=="idle" and seq and seq==before and key not in self.restoring
                and prev.get("advice",{}).get("code")==WAIT and now>=prev["advice"]["deadline"]):
            prev["advice"]=advance(prev["advice"],[],now,self.minutes,tick=True)
            dirty=True
        if dirty:self.save(entry,now)
        ctx=groups.get(key,{})
        return {**audit,"scanGap":int(bool(ctx.get("bridge"))),"firstView":int(event=="base"),"reviewed":reviewed,"fresh":fresh,"possible":possible,"restored":restored,"lost":gap,"people":people,
                "linked":linked,"visual":visual,"repeatRows":repeat,"holes":ctx.get("holes",0),
                "fixed":ctx.get("fixed",0),"verified":0,"records":self.count,
                "total1":groups.get("1",{}).get("total",0),"total2":groups.get("2",{}).get("total",0),
                "pending1":groups.get("1",{}).get("pending",0),"pending2":groups.get("2",{}).get("pending",0)}


class History:
    def __init__(self,root,registry=None,minutes=5):
        if not 1<=minutes<=1440:raise ValueError("minutes")
        self.minutes=minutes
        self.registry=registry or Registry()
        # Disabled groups are not opened for reading. Prune expired ciphertext
        # on the next session even when a group is no longer being observed.
        for n in range(1,len(self.registry.names)+1):
            if n in self.registry.enabled:continue
            p=self.registry.path(root,n)
            if p.exists():
                with closing(sqlite3.connect(p)) as db, db:
                    purged=db.execute("DELETE FROM history WHERE expires<=?",(int(time.time()),))
                    if purged.rowcount and not db.execute("SELECT 1 FROM history LIMIT 1").fetchone():
                        db.execute("DELETE FROM checkpoint WHERE id=1")
        self.stores=[Ledger(self.registry.path(root,n)) if n in self.registry.enabled else None
                     for n in range(1,len(self.registry.names)+1)]
        self.trial=None
        for n,s in enumerate(self.stores,1):
            if s is not None:
                s.staff=self.registry.staff.get(n,())
                s.minutes=minutes
        self.cache=[""]*len(self.stores)
        self.accept(0,[],"idle")

    def observe(self,g,rows,state,layout,marks,bottom):
        # A single transition frame can omit bubbles. Keep the committed tail
        # untouched until another title-checked observation confirms the change.
        if g not in self.registry.enabled:raise ValueError("disabled group")
        store=self.stores[g-1]
        prev=store.data["groups"].get(str(g),{})
        ids=[store.signature(g,x) for x in rows]
        if not bottom or state=="scroll":
            self.trial=None
            return self.accept(g,rows,"scroll",layout,marks)
        if prev and state!="reframe" and prev.get("layout")==layout and prev.get("ids")!=ids:
            key=(g,layout,ids,marks)
            if not self.trial or self.trial[0]!=key:
                self.trial=(key,state if state!="idle" else "base")
                return dict(self.accept(g,rows,"idle",layout,marks),**self.counters(),checking=1)
            if not rows:
                return dict(self.accept(g,rows,"idle",layout,marks),**self.counters(),blind=1)
            state=self.trial[1]
        self.trial=None
        return self.accept(g,rows,state,layout,marks)

    def counters(self,active=0):
        out={name+str(n):s.data["groups"].get(str(n),{}).get(field,0)
                for n,s in enumerate(self.stores,1) if s is not None
                for name,field in (("total","total"),("pending","pending"),("holes","holes"),("fix","fixed"))}

        now=int(time.time())
        out["minutes"]=self.minutes
        for n,s in enumerate(self.stores,1):
            if s is None:continue
            decision=s.data["groups"].get(str(n),{}).get("advice",{})
            live=active==n and str(n) not in s.restoring
            out.update({k+str(n):v for k,v in snapshot(decision,now,live).items()})
        return out

    def views(self):
        return self.cache

    def accept(self,g,rows,state,layout=None,marks=None):
        if g and g not in self.registry.enabled:raise ValueError("disabled group")
        report={"enabled":len(self.registry.enabled)}
        for n,s in enumerate(self.stores,1):
            if s is None:continue
            active=g==n
            was=s.last_clean
            r=s.accept(n if active else 0,rows if active else [],state if active else "idle",layout=layout if active else None,marks=marks if active else None)
            if active:
                report.update({k:v for k,v in r.items() if not k.startswith(("total","pending"))})
            if s.last_clean!=was or (active and state!="idle"):
                self.cache[n-1]=s.latest(n)
            report["entries"+str(n)]=s.count
        report.update(self.counters(g if state not in ("scroll","error") else 0))
        return report


def choose(active,found):
    if active not in (1,2) or len(found)!=1:
        return 0
    target,y=found[0]
    return int(y) if target==3-active and 76<=y<=733 else 0


def emit(obj):
    print(json.dumps(obj,ensure_ascii=True,separators=(",",":")),flush=True)


def needs_scan(numbers,visible):
    if numbers.get("checking") or numbers.get("blind"):return False
    return bool(numbers.get("scanGap") or visible.get("longCut") or
                (visible.get("cut") and numbers.get("firstView")))


def main():
    root=Path(os.environ["LOCALAPPDATA"])/"Polaris"/"Reader-v08"
    registry=Registry.load(root)
    if sys.argv[1:]==["--archive"]:
        q=json.loads(sys.stdin.buffer.readline(4096))
        emit(archive(root,registry,q["group"],q["query"],q["page"],q["mode"]))
        return
    preview=Session.from_env(os.environ,link_to_preview)
    obs=adaptive.Adaptive(w.LocalTextRecognizer(),registry)
    history=None
    pipe=sys.stdin.buffer
    while True:
        frame=adaptive.receive(pipe)
        if frame is None:
            break
        try:
            out=obs.sample(frame)
            g=out.get("group",0)
        except Exception:
            obs.reset()
            emit({"state":"error"})
            continue
        # Do not commit until the host verifies that the same authorized title
        # and window survived OCR. The committed response only goes to this pipe.
        if not g:
            emit(out)
            continue
        emit({"state":"pending","group":g,"titleBox":out["titleBox"]})
        if pipe.read(1)!=b"Y":
            break
        try:
            if history is None:
                history=History(root,registry,int(os.environ.get('POLARIS_OBSERVE_MINUTES','5')))
            if out["state"]=="back":
                store=history.stores[g-1]
                added=store.backfill(g,obs.recovered)
                if added or store.repair:history.cache[g-1]=store.latest(g)
                out["visible"].update(history.counters(),resolved=store.repair,backSkip=store.backskip)
                v=out["visible"]
                stats=w.metrics(obs.recovered)
                v.update(backAdded=added,backRows=stats["count"],backLong=stats["long"],
                         backMarks=stats["longMarks"],backImage=stats["image"],back06=stats["tag6"])
                out["local"]=w.preview(obs.recovered)
                out["histories"]=history.views()
                emit(out)
                continue
            geometry=[out["visible"][k] for k in ("width","height","dpi","listEdge","rightEdge","composer","header")]
            original=out["state"]
            numbers=history.observe(g,obs.items,original,geometry,obs.marks,not obs.away)
            if numbers.get("checking") or numbers.get("blind"):
                out["state"]="checking" if numbers.get("checking") else "blind"
                out.update(target=0,canScan=False,local="")
            elif numbers["lost"]:out["state"]="gap"
            elif numbers["fresh"]:out["state"]="append"
            elif numbers["possible"]:out["state"]="shift"
            elif original in ("gap","append","shift"):out["state"]="same"
            out["canScan"]=out["canScan"] and needs_scan(numbers,out["visible"])
            count=numbers["fresh"]+numbers["possible"]
            out["delta"]=w.metrics(obs.items[-count:] if count else [])
            if obs.items:
                tail=obs.items[-1]
                last=tail.message
                hold={'OCR_PARTIAL':1,'SKU_UNCERTAIN':2}.get(last.status,0)
                numbers['tailHold']=hold
                if hold:numbers['judge'+str(g)]=REVIEW
                elif numbers.get('judge'+str(g))==REVIEW:
                    staff=history.stores[g-1].staff
                    if (last.direction=='INBOUND' and last.kind=='TEXT' and
                            w.clean(last.text).startswith('@北极星') and not mention(last)):
                        numbers['reviewWhy']=3
                    elif staff and last.direction=='INBOUND' and (not last.sender_name or
                            tail.source!='label' or tail.score<.88):
                        numbers['reviewWhy']=4
                    else:numbers['reviewWhy']=5
            if preview:
                try:
                    out["preview"],facts=preview.step(history,g,numbers,out["state"],obs.items if not obs.away else ())
                    numbers.update(facts)
                    from rehearsal import GROUPS
                    if (1<=g<=3 and history.registry.names[g-1]==GROUPS[g-1] and obs.items
                            and not obs.away and out["state"] in ("base","idle","same","append")
                            and not numbers.get("checking") and not numbers.get("blind")):
                        row=obs.items[-1].message
                        if row.direction=="INBOUND" and row.kind=="TEXT":
                            out["question"]=(row.text or "")[:480]
                            out["actor"]=(row.sender_name or "")[:54]
                        if facts.get("pReady"):out.update(preview.jobs[g]["card"])
                except Exception:
                    out["preview"]="预演暂不可用，请人工核对"
                    numbers["pState"]=3
            out["visible"].update(numbers)
            out["histories"]=history.views()
            emit(out)
        except Exception:
            emit({"state":"storage"})
            break


if __name__=="__main__":
    sys.modules["integrated"]=sys.modules[__name__]
    main()
