"""B only. List OCR is a hint. Only group search results or the members pane prove a group."""
import collections
import unicodedata
from difflib import SequenceMatcher
import hashlib
import json
import re
import time
import threading

import numpy as np
import adaptive
import watch as w
from advice import staff_key
from contract22 import TARGETS, group_name
from inspect02 import Box, single, composer

PROBE=250
SWEEP_INTERVAL=30*60
BUILTINS={"文件传输助手","企业微信团队","企业微信","腾讯会议","微信团队","服务通知","群发助手","联系人","微信支付","邮件","工作台","消息"}

def red(px):
    b,g,r=px.astype(np.int16).transpose(2,0,1)
    return (r>205)&(r-g>70)&(r-b>70)

def external_start(a,selected):
    # On Windows, subpixel text rendering leaves green/blue specks on regular
    # characters. Only a contiguous badge background after the name counts.
    b,g,r=a.astype(np.int16).transpose(2,0,1)
    bg=((r>91)&(r<149)&(g-r>48)&(b>237)&(g>152) if selected else
        (g-r>13)&(g-b>5)&(b>180)&(r>165))
    starts=np.flatnonzero(bg.sum(0)>=4)
    ink=(r>166) if selected else (a.min(2)<166)
    for part in np.split(starts,np.where(np.diff(starts)>3)[0]+1):
        if (len(part)>13 and 18<part[-1]-part[0]<39 and part[0]>18
                and not ink[:,part[-1]+6:].any()):
            return int(part[0])
    return None

def read_label(px,box,ocr,strict=False):
    a=box.crop(px)
    if a.size==0:return "",False
    blue,green,r=a.astype(np.int16).transpose(2,0,1)
    selected=(blue-r>80).mean()>.4
    ink=(r>166) if selected else (a.min(2)<166)
    cols=np.flatnonzero(ink.any(0))
    if not len(cols) or cols[0]>14:return "",False
    cut=external_start(a,selected)
    external=cut is not None
    if external:cols=cols[cols<cut-1]
    if not len(cols):return "",False
    end=int(cols[-1])
    if end<10 or end>=a.shape[1]-3:return "",False
    stop=min(box.right,box.left+end+4)
    words=ocr.read(px,Box(box.left,box.top,stop,box.bottom),single_line=True)
    if len(words)!=1 or words[0].score<(.94 if strict else .87):return "",external
    name=words[0].text.strip()
    if not group_name(name) or name in BUILTINS:return "",external
    return name,external

def badge_age(label,now):
    # Approximate upper bound. Use the station clock supplied by the server,
    # not the employee's desktop clock or a chat bubble's relative position.
    value=re.sub(r"\s","",label)
    if value=="刚刚":return 60
    match=re.fullmatch(r"([1-3])分钟前",value)
    if match:return (int(match[1])+1)*60
    match=re.fullmatch(r"([01]?\d|2[0-3])[:：]([0-5]\d)",value)
    if match:
        age=((now+8*3600)%86400-int(match[1])*3600-int(match[2])*60)%86400
        if age<=240:return age
    return None

def stamp_label(px,box,ocr):
    labels=ocr.read(px,box)
    if not labels:return None
    last=max(labels,key=lambda v:v.box.right)
    if last.score<.90 or last.box.right<box.right-20:return None
    return last.text

def list_rows(px,geo,ocr,cache,on_badge=None,on_row=None):
    b=geo.listing
    tile=b.crop(px)
    ch=tile.astype(np.int16)
    sel=(ch[:,:,0]-ch[:,:,2]>80)&(ch[:,:,0]-ch[:,:,1]>30)&(ch[:,:,0]>210)
    hi=np.flatnonzero(sel[:,40:-10].mean(1)>.51)
    pitch=int(hi[-1]-hi[0]+1) if len(hi) and 58<=hi[-1]-hi[0]+1<=77 else 67
    start=int(hi[0])%pitch if len(hi) else 0
    # On scrolled pages, infer the pitch offset from the horizontal row separators.
    if not len(hi):
        seams=np.flatnonzero((tile[:,23:-24,0]<244).mean(1)>.96)
        if len(seams)>1:
            offset=[int(i+1)%pitch for i in seams if i+pitch in seams]
            if offset:start=collections.Counter(offset).most_common(1)[0][0]
    if start>pitch-8:start-=pitch
    badges=red(px[b.top:b.bottom,b.left+40:b.left+76])
    main=int(red(px[116:146,28:54]).sum()>14)
    rows=[]
    for top in range(b.top+start,b.bottom-33,pitch):
        cy=top-b.top
        unread=bool(badges[max(0,cy+3):cy+23].sum()>15)
        # Skip empty rows even when the main navigation icon has a red mark.
        if np.std(px[top+12:top+48,b.left+14:b.left+61])<5 and not unread:continue
        box=Box(b.left+70,top+10,b.right-5,top+pitch//2+1)
        if box.width<68:continue
        key=w.token(box.crop(px))
        now=time.monotonic()
        if key not in cache or cache[key][2]<=now:
            if len(cache)>=240:cache.clear()
            name,ext=read_label(px,box,ocr)
            # A missed label must not poison that avatar's entry indefinitely.
            cache[key]=(name,ext,now+(120 if name else 18))
        name,ext,_=cache[key]
        if unread and name and on_badge and top+56<=b.bottom:
            on_badge(name,Box(b.right-75,top+32,b.right-4,top+57))
        if on_row:on_row(name,unread,box,top,pitch)
        rows.append((name,unread,ext))
    return rows,main

def clipped_hint(px,box,ocr,labels):
    # A shortened title can prioritize a search, never prove a contact, supply
    # a message timestamp, or authorize a click, a supplier or a duty reply.
    words=ocr.read(px,box,single_line=True)
    if len(words)!=1 or words[0].score<.89:return 0
    text=words[0].text.strip()
    if text in BUILTINS:return 0
    prefix=re.sub(r"(?:…+|\.{2,}|。{2,})$","",text).strip()
    if len(prefix)<4 or not group_name(prefix):return 0
    if prefix==text and not (box.crop(px)[:,-6:].min(2)<166).any():return 0
    hits=[g for g,n in labels.items() if n.startswith(prefix) and len(n)>len(prefix)]
    return hits[0] if len(hits)==1 else 0

def unread_row(frame,geo,ocr,target,*,return_center=False,return_editor=False):
    if return_center and target not in (TARGETS[3], TARGETS[0]):return None
    # Never click a cached coordinate. Read the entire label and badge on this
    # frame, exclude selected/partial rows and require an unambiguous match.
    px=frame.pixels
    hits=[]
    def check(name,badge,box,top,pitch):
        if name!=target:return
        hits.append(None)
        if (not badge and not (return_center or return_editor)) or top<geo.listing.top or top+pitch>geo.listing.bottom:return
        side=box.crop(px).astype(np.int16)
        if (side[:,:,0]-side[:,:,2]>80).mean()>.35:return
        if read_label(px,box,ocr,strict=True)[0]!=target:return
        if not (return_center or return_editor):
            mark=red(px[top+2:top+24,geo.listing.left+42:geo.listing.left+70])
            yy,xx=np.where(mark)
            if not (16<=len(xx)<=420 and 4<=np.ptp(xx)<=26 and 4<=np.ptp(yy)<=20):return
        guard=Box(geo.listing.left+40,top+2,box.right,box.bottom)
        hits[-1]=dict(state="sidebar",guard=frame.physical(guard),x=box.left+20,y=top+22)
    list_rows(px,geo,ocr,{},on_row=check)
    return hits[0] if len(hits)==1 else None

def idle_center(frame,geo,ocr):
    # Unrecognized foreground chat. Check only the empty field's pixels,
    # never read a draft or the conversation. No typing, searching or scrolling.
    from inspect02 import search_box
    px=frame.pixels
    if frame.dpi!=96:return None
    query=search_box(px,geo)
    if not query or not single(ocr,px,query,"搜索",.90):return None
    b=geo.chat
    entry=Box(b.left+19,b.bottom+36,b.right-20,len(px)-49)
    if entry.width<340 or entry.bottom-entry.top<36:return None
    body=entry.crop(px)
    if not body.size or (body.min(2)>248).mean()<.94:return None
    yy,xx=np.where(body.min(2)<235)
    if len(xx) and (max(xx)>=21 or np.ptp(xx)>2 or max(yy)>=37):return None
    hit=unread_row(frame,geo,ocr,TARGETS[3],return_center=True)
    if hit:
        hit.update(state="return_center",dest=4,title=frame.physical(geo.title),
                   chat=frame.physical(b),entry=frame.physical(entry))
    return hit

def member_panel(px,geo,ocr):
    x=geo.chat.right+3
    if px.shape[1]-x<95:return False
    box=Box(x,geo.chat.top,min(px.shape[1]-5,x+135),min(geo.chat.bottom,geo.chat.top+148))
    return any(v.score>=.91 and re.match(r"^群成员(?:[·•. ]|\d|$)",v.text) for v in ocr.read(px,box))

class Reporter:
    """Coalesce observations between HTTP polls. No transcript, query or contact label on the wire."""
    def __init__(self):
        self.pending=collections.OrderedDict()
        self.metrics=None
        self.lock=threading.Lock()
        self.due=0
    def stat(self,metrics):
        with self.lock:self.metrics=metrics
    def event(self,name,proof,badge=False,status="",binding=None):
        with self.lock:
            if len(self.pending)<320:
                self.pending[(name,proof)]=[name,proof,bool(badge),status]+([binding] if binding else [])
    def batch(self):
        with self.lock:
            if self.metrics is None or time.monotonic()<self.due:return None
            self.due=time.monotonic()+7
            return dict(scan=self.metrics,events=list(self.pending.values())[:18])
    def ack(self,b):
        with self.lock:
            for e in b['events']:
                k=tuple(e[:2])
                if self.pending.get(k)==e:self.pending.pop(k)

class Finder:
    def __init__(self,q):
        self.q=q
        self.report=q.report
        self.catalog={}
        self.cache={}
        self.names=dict(enumerate(TARGETS,1))
        self.probes={}
        self.hints={}
        self.cool={}
        self.next_read=self.next_probe=self.last_switch=0
        self.seen={}
        self.visited={}
        self.visit_report={}
        self.current=""
        self.probe=""
        self.verifying=None
        self.attempted_bindings={}
        self.attempts={}
        self.last_scan=0
        self.debug=collections.deque(maxlen=24)
        self.metrics={}
        self.proved_badges={}
        self.sessions={}
        self.flags={}
        self.page=0
        self.pages=0
        self.sweep_at=time.monotonic()+SWEEP_INTERVAL
        self.sweep_retry=0
        self.epoch={}
        self.last_frame={}
        self.last_key=""
        self.last_side=""
        self.no_change=0
        self.global_badge=0
        self.first_badges={}
        self.day_badges={}
        self.started35=None
        self.channel_badges={}
        self.started38=None
        self.stamp_cache={}
        self.scanned_window=None
        self.clear_at={}
        self.failures={}
        self.intent=None
        self.pending_visit=None
        self.direct_count=0

    def blocked(self,name,now):
        state=self.failures.get(name)
        if state and state[1]<=now:
            self.failures.pop(name,None)
            return False
        return bool(state and state[0]>=3)

    def start_visit(self,dest):
        # Only scheduled observation attempts consume a retry. The outbox
        # owns its own lease and must never inherit discovery backoff.
        intent=self.intent
        self.intent=None
        if not intent or intent[0]!=dest or self.q.current():return False
        self.pending_visit=intent
        return True

    def finish_visit(self,reason=""):
        if not self.pending_visit:return
        dest,name,kind,direct=self.pending_visit
        self.pending_visit=None
        now=time.monotonic()
        if not reason:
            self.failures.pop(name,None)
            if direct:
                self.direct_count+=1
                self.record("direct-ok",room=dest)
            return
        if self.q.current() or self.blocked(name,now):return
        count=self.failures.get(name,(0,))[0]+1
        if len(self.failures)>=360 and name not in self.failures:
            self.failures={n:x for n,x in self.failures.items() if x[1]>now}
            if len(self.failures)>=360:self.failures.pop(next(iter(self.failures)))
        self.failures[name]=(count,now+1800,kind,reason)
        if count>=3:
            self.record("paused",room=dest,kind=kind,reason=reason,seconds=1800)
        elif dest!=PROBE:
            self.cool[dest]=now+(12 if direct else 35)
        if dest==PROBE:self.verifying=None

    def navigation(self,now,unresolved):
        blocked=[]
        for n,(count,until,kind,reason) in list(self.failures.items()):
            if not self.blocked(n,now):continue
            room=next((i for i,label in self.names.items() if label==n),0)
            blocked.append([room,kind,reason,min(1800,max(1,int(until-now)))])
        # Never transmit a contact label or an unconfirmed search term.
        return dict(direct=min(self.direct_count,9999999),unknown=unresolved,
                    paused=len(blocked),detail=sorted(blocked,key=lambda x:(not x[0],-x[3]))[:10])

    def record(self,stage,**counts):
        # No labels, queries, screenshots or messages in maintenance telemetry.
        if not hasattr(self.q,"folder"):return
        if stage:
            self.debug.append(dict(at=int(time.time()),stage=stage,**counts))
        try:
            tmp=self.q.folder/"discovery293.tmp"
            tmp.write_text(json.dumps(dict(at=int(time.time()),scan=self.metrics,
                                           recent=list(self.debug))),"utf8")
            tmp.replace(self.q.folder/"discovery293.json")
        except OSError:pass

    def retry(self,name,now):
        # Reserve a retry before interacting with the desktop. A missing popup
        # or a foreground change can prevent Q from ever reaching Python.
        count=self.attempts.get(name,0)+1
        self.attempts[name]=count
        _,badge,likely=self.probes[name]
        delays=(16,40,100,240) if badge else (25,90,300,600) if likely else (90,600,1800)
        self.cool[name]=now+delays[min(count-1,len(delays)-1)]
        self.record("probe",attempt=count,badge=bool(badge),likely=bool(likely),length=len(name))

    def sync(self):
        s=self.q.schedule
        if time.monotonic()-s.get("read",0)>18:return {}
        bindings=s.get("bindings",{})
        for name,token in bindings.items():
            if getattr(self,"binding_ids",{}).get(name)!=token:self.failures.pop(name,None)
        self.binding_ids=dict(bindings)
        self.catalog={int(i):row for i,row in s.get("directory",{}).items()}
        if "globalStaff" in s:
            # Compact directory rows leave policy[4] empty; use the one global list.
            for policy in self.catalog.values():policy[4]=s["globalStaff"]
        self.names=dict(enumerate(TARGETS,1))
        self.names.update({g:v[0] for g,v in self.catalog.items()})
        now=time.monotonic()
        # An off-screen badge found on a lower page can outlive the search dropdown.
        for i,policy in self.catalog.items():
            seen=self.proved_badges.pop(policy[0],None)
            if seen is not None and now-seen<240 and policy[1]=="客户群":
                self.hints[i]=seen
        self.proved_badges={n:t for n,t in self.proved_badges.items() if now-t<240}
        return s

    def scan(self,px,geo,ocr):
        now=time.monotonic()
        s=self.sync()
        if not s.get("monitor"):
            self.first_badges.clear()
            self.channel_badges.clear()
            self.clear_at.clear()
            self.hints.clear()
            self.proved_badges.clear()
            self.last_scan=0
            return
        if self.q.current():return
        if not self.last_scan or now-self.last_scan>45:
            # Reacquire the sidebar after startup, screen lock or a lost feed.
            # Keep session tails so recovery cannot turn old messages into new ones.
            self.next_read=self.next_probe=0
            self.hints.clear()
            self.proved_badges.clear()
            self.cache.clear()
            self.stamp_cache.clear()
            for name in self.probes:
                self.cool.pop(name,None)
            self.attempts.clear()
            self.probes.clear()
            self.record("rescan")
        self.last_scan=now
        if self.scanned_window!=s.get("window"):
            self.first_badges.clear()
            self.stamp_cache.clear()
            self.clear_at.clear()
            self.next_read=0
            self.scanned_window=s.get("window")
        if now<self.next_read:return
        if self.last_key!=s.get("window",""):
            self.last_key=s.get("window","")
            self.visited.clear()
        for i,policy in self.catalog.items():
            if self.epoch.get(i)!=policy[2]:
                if i in self.epoch:
                    self.first_badges.pop(policy[0],None)
                    self.failures.pop(policy[0],None)
                self.epoch[i]=policy[2]
                self.visited.pop(i,None)
                self.cool.pop(i,None)
        self.next_read=now+(1 if self.page else 5)
        self.cool={k:v for k,v in self.cool.items() if v>now}
        self.first_badges={name:x for name,x in self.first_badges.items() if x[1]>now}
        learning=s.get("learning35",{}).get("active") and getattr(self.q,"learner",None)
        if not learning:
            self.day_badges.clear()
            self.started35=None
        elif self.started35 is None:self.started35=s["now"]
        self.day_badges={n:t for n,t in self.day_badges.items() if t>now}
        ch_cfg=s.get("channel38",{})
        ch_rooms=ch_cfg.get("rooms",[]) if ch_cfg.get("enabled") else []
        ch_names={self.names[r] for r in ch_rooms if r in self.names and r!=4}
        if not ch_names:
            self.channel_badges.clear()
            self.started38=None
        elif self.started38 is None:self.started38=s["now"]
        self.channel_badges={n:t for n,t in self.channel_badges.items() if t>now}
        def record(name,box):
            # Only a recent red mark during this shift can qualify on a first
            # visit. No contact text is kept and no hint authorizes a click.
            if name==TARGETS[3]:return
            need_ch=name in ch_names
            need_duty=bool(s.get("active") and s.get("shiftStart"))
            need_learn=bool(learning and name not in TARGETS)
            if not (need_ch or need_learn or need_duty):return
            token=w.token(box.crop(px))
            if token not in self.stamp_cache:
                if len(self.stamp_cache)>96:self.stamp_cache.clear()
                self.stamp_cache[token]=stamp_label(px,box,ocr)
            age=badge_age(self.stamp_cache[token] or "",s["now"])
            if need_ch and age is not None and self.started38 is not None and s["now"]-age>=self.started38-60:
                self.channel_badges[name]=now+90
            if learning:
                if need_learn and age is not None and s["now"]-age>self.started35:
                    self.day_badges[name]=now+90
                return
            if need_duty and age is not None and (s["now"]-age>=s["shiftStart"] or
                 age==60 and self.clear_at.get(name,0)>=s["shiftStart"]):
                self.first_badges.setdefault(name,(s["window"],now+max(30,300-age)))
        partial=set()
        def shorten(name,badge,box,top,pitch):
            if not name and badge:
                hit=clipped_hint(px,box,ocr,self.names)
                if hit and hit in self.catalog and self.catalog[hit][1]=="客户群":
                    partial.add(hit)
        rows,main=list_rows(px,geo,ocr,self.cache,record,shorten)
        self.global_badge=main
        self.last_side=hashlib.sha256(str(rows).encode()).hexdigest()[:16]
        byname={n:g for g,n in self.names.items()}
        other=skipped=visible=dots=unresolved=0
        self.flags={}
        for name,badge,external in rows:
            dots+=int(badge)
            if not name:
                skipped+=1
                other+=int(badge)
                unresolved+=int(badge)
                continue
            if not badge and name!=TARGETS[3]:
                self.proved_badges.pop(name,None)
                if len(self.clear_at)>320:self.clear_at.clear()
                self.clear_at[name]=s.get("now",0)
            g=byname.get(name,0)
            if g:
                if self.catalog.get(g,[None,None])[1] in ("忽略","进货群","内部群","工作群"):continue
                self.flags[g]=badge
                visible+=1
                self.report.event(name,"列表",badge,"有未读" if badge else "")
                if badge:
                    if g not in self.hints:self.cool.pop(g,None)
                    self.hints[g]=now
                else:self.hints.pop(g,None)
            else:
                other+=int(badge)
                previous=self.probes.get(name)
                changed=badge and not (previous and previous[1])
                if changed:
                    self.attempts.pop(name,None)
                    self.cool.pop(name,None)
                self.probes[name]=(now,badge,external or "群" in name)
        self.probes={n:x for n,x in self.probes.items() if now-x[0]<360 and n not in byname}
        self.attempts={n:a for n,a in self.attempts.items() if n in self.probes}
        for i in partial:
            if i not in self.flags and i not in self.hints:self.hints[i]=now
        self.hints={k:v for k,v in self.hints.items() if now-v<240}
        nav=self.navigation(now,unresolved)
        self.report.stat(dict(visible=visible,other=other,dots=dots,total=main,page=abs(self.page),skipped=skipped,nav=nav))
        self.metrics=dict(nav=nav,nextSweep=max(0,int(self.sweep_at-now)),rows=len(rows),known=visible,unread=dots,unresolved=unresolved,
                          external=sum(int(x[2]) for x in rows),pending=len(self.probes),
                          unreadCandidates=sum(int(x[1]) for x in self.probes.values()),
                          freshStamps=len(self.first_badges),page=self.page)
        self.record("")

    def proved(self,name):
        self.finish_visit()
        self.failures.pop(name,None)
        if self.verifying and self.verifying[0]==name:
            self.report.event(name,"群聊",binding=self.verifying[1])
            self.verifying=None
            self.record("supplier-proof",length=len(name))
            return
        if name in self.names.values():return
        hint=self.probes.get(name,(0,False,False))
        self.report.event(name,"群聊",hint[1],"有未读" if hint[1] else "")
        if hint[1]:self.proved_badges[name]=hint[0]
        self.record("proved",badge=bool(hint[1]),length=len(name))
        self.probes.pop(name,None)
        self.cool[name]=time.monotonic()+90
    def visited_group(self,g,status="已查看"):
        now=time.monotonic()
        self.visited[g]=now
        if self.failures.get(self.names[g],(0,0,""))[2]=="room":
            self.failures.pop(self.names[g],None)
        self.hints.pop(g,None)
        prev,old=self.visit_report.get(g,(0,""))
        if now-prev>=18 or status!=old:
            self.report.event(self.names[g],"查看",False,status)
            self.visit_report[g]=now,status
    def fresh_badge(self,name):
        # Consume the hint once. Only an independently verified message can start duty.
        unread=self.first_badges.pop(name,None)
        return bool(unread and unread[0]==self.q.schedule.get("window") and
                    time.monotonic()<unread[1])
    def fresh_channel_badge(self,name):
        until=self.channel_badges.pop(name,0)
        return bool(until and time.monotonic()<until)

    @staticmethod
    def deadlines(s,within=0):
        if not s.get("active"):return set()
        out=set()
        for g in s.get("rooms",[]):
            row=s.get("rows",{}).get(str(g),{})
            if (row.get("state")=="待回群复核" or
                    row.get("state")=="等待人工" and row["due"]<=s["now"]+within):
                out.add(g)
        return out

    def can_page(self):
        s=self.sync()
        return bool(s.get("monitor") and not self.q.current() and not self.deadlines(s,10))

    def begin_sweep(self):
        # A suppressed request (employee activity, a new job) doesn't spend 30 minutes.
        self.sweep_at=time.monotonic()+SWEEP_INTERVAL
        self.record("sweep-start")

    def choose(self,v):
        s=self.sync()
        now=time.monotonic()
        g=v["group"]
        if not s.get("monitor") or v.get("dest") or v.get("ticket") or v.get("fresh") or self.q.current():return
        # An empty inbox must not generate a calibration search or a room tour.
        due=self.deadlines(s)
        if now-self.last_switch<2:return
        if self.sessions.get(g,{}).get("candidate") and self.sessions[g]["sent"] and now-self.sessions[g]["sent"]<4:return
        bindings=s.get("bindings",{})
        dests=[]
        for i in due | self.hints.keys():
            if i==g or i not in self.names or self.names[i] in bindings:continue
            if i not in (1,2,3) and (i not in self.catalog or self.catalog[i][1]!="客户群"):continue
            if self.blocked(self.names[i],now):continue
            # A due recheck must not inherit a normal 35s navigation cooldown.
            if i not in due and now<self.cool.get(i,0):continue
            dests.append(i)
        if dests:
            def rank(i):
                return (0 if i in due else 1 if self.flags.get(i) else 2,self.visited.get(i,0),i)
            dest=min(dests,key=rank)
            self.cool[dest]=now+35
            self.last_switch=now
            self.intent=(dest,self.names[dest],"room",False)
            self.record("due" if dest in due else "unread",room=dest)
            v.update(dest=dest,query=self.names[dest])
            return
        # Keep the current group until the server processes its recheck.
        if g in due:return
        if now>=self.next_probe:
            self.verifying=None
            # Only explicit supplier binding requests may search without a red badge.
            self.attempted_bindings={k:t for k,t in self.attempted_bindings.items() if t in bindings.values()}
            for name,token in bindings.items():
                if (name not in TARGETS and group_name(name) and
                        self.attempted_bindings.get(token,0)<=now and not self.blocked(name,now)):
                    self.intent=(PROBE,name,"binding",False)
                    self.attempted_bindings[token]=now+90
                    self.verifying=(name,token)
                    self.probe=name
                    self.next_probe=now+15
                    v.update(dest=PROBE,query=name)
                    return
            todo=[n for n,(seen,badge,_) in self.probes.items() if badge and now-seen<240
                  and n not in bindings and n not in self.names.values()
                  and not self.blocked(n,now) and self.cool.get(n,0)<=now]
            if todo:
                n=max(todo,key=lambda k:(-self.attempts.get(k,0),self.probes[k][2],self.probes[k][0]))
                self.probe=n
                self.next_probe=now+15
                self.intent=(PROBE,n,"probe",False)
                self.retry(n,now)
                v.update(dest=PROBE,query=n)
                return
        if now>=self.sweep_at and now>=self.sweep_retry and self.can_page():
            self.sweep_retry=now+30
            v["sweep"]=1

    def dynamic(self,frame,geo,ocr,g,expected):
        px=frame.pixels
        state,entry,_=composer(px,geo,ocr,"")
        if state!="empty":return {"state":"busy","group":g},None
        if expected and expected!=g:return {"state":"title"},None
        confirmed=member_panel(px,geo,ocr)
        if not confirmed:
            self.report.event(self.names[g],"定位",False,"未确认群成员")
        if not confirmed or self.catalog[g][1] in ("忽略","进货群","内部群","工作群") or not self.q.schedule.get("monitor"):
            rows,away,diag=[],False,{"noDir":1}
        else:
            rows,away,_,diag=w.read_chat(px,ocr,geo.chat)
        if away:return {"state":"scroll"},None
        rows=adaptive.attach_senders(px,geo.chat,rows,ocr)
        b=geo.chat
        return (dict(state="pending",group=g,title=frame.physical(geo.title),
                     chat=frame.physical(Box(b.left+2,b.top+1,b.right-10,b.bottom-2)),entry=frame.physical(entry)),
                dict(group=g,items25=rows,proved25=confirmed,uncertain25=bool(diag.get("noDir",0)) if isinstance(diag,dict) else True))

    def commit(self,out,task):
        g=out["group"]
        v=dict(group=g,state="observed",readState="ready",fresh=0,hold=0)
        s=self.sync()
        policy=self.catalog.get(g)
        if not s.get("monitor"):
            self.first_badges.clear()
            self.channel_badges.clear()
            self.clear_at.clear()
            self.sessions.pop(g,None)
            return v,False
        if not policy or policy[1]=="忽略" or not out.get("proved25"):
            if g in self.names:
                self.report.event(self.names[g],"定位",False,"未确认群成员")
            self.sessions.pop(g,None)
            self.cool[g]=time.monotonic()+180
            return v,False
        if policy[1] in ("进货群","内部群","工作群"):
            self.sessions.pop(g,None)
            self.visited_group(g)
            return v,False
        rows=out["items25"]
        learner=getattr(self.q,"learner",None)
        learning_check=False
        if learner and not task:
            try:
                learning_check=learner.observe(s,policy,g,rows,out["uncertain25"],
                                self.day_badges.pop(policy[0],0)>time.monotonic())
            except Exception:
                # Never stop the existing duty or purchase worker for a learning fault.
                self.record("learning-fault",room=g)
        def key(row):
            m=row.message
            sign=[m.direction,m.kind,m.text or "",staff_key(m.sender_name or "")]
            return hashlib.sha256(repr(sign).encode()).hexdigest()[:24]
        tail=[key(row) for row in rows][-10:]
        marker=(s.get("window"),policy[2])
        last=self.sessions.get(g)
        stamp=time.monotonic()
        baseline=not last or last["marker"]!=marker
        recent=self.fresh_badge(policy[0])
        if baseline:
            # A newly invited group may already have its first question.
            # Never replay a previous shift, an edited staff policy, an
            # unchanged already-seen message, or a timer after a restart.
            seed=bool(recent
                      and tail and not out["uncertain25"] and s.get("active")
                      and g in s.get("rooms",[]) and not s["rows"].get(str(g))
                      and (not last or last["marker"][0]!=marker[0] and last["tail"]!=tail))
            self.record("baseline",room=g,rows=len(tail),fresh=seed,uncertain=bool(out["uncertain25"]))
            last=self.sessions[g]=dict(marker=marker,tail=[] if seed else tail,stable=0,seq=0,candidate="",sent=0,status="已建立基线",check=0)
        if last["tail"]!=tail:
            old=last["tail"]
            overlap=next((n for n in range(min(len(old),len(tail)),0,-1) if old[-n:]==tail[:n]),0)
            append=bool(tail and (not old or overlap and overlap<len(tail)))
            last.update(tail=tail,stable=0,candidate="",status="消息待核对",sent=0,check=0)
            if append:
                last["seq"]+=1
                last["status"]="人工发言" if rows[-1].message.direction=="OUTBOUND" else "有新文字" if rows[-1].message.kind=="TEXT" else "已查看"
                v["fresh"]=1
                if g in s.get("rooms",[]) and s.get("active"):
                    last["candidate"]=hashlib.sha256((str(g)+repr(marker)+str(last["seq"])+repr(tail)).encode()).hexdigest()[:32]
        else:last["stable"]+=1
        self.visited_group(g,last["status"])
        if last["stable"]<1 or learning_check:
            v["readState"]="checking"
            return v,False
        if g not in s.get("rooms",[]) or not s.get("active") or not policy[3] or policy[1]!="客户群":
            return v,False
        row=rows[-1] if rows else None
        who=staff_key(row.message.sender_name or "") if row else ""
        good=bool(row and row.message.direction=="INBOUND" and row.message.kind=="TEXT" and
            (row.message.text or "").strip() and who and who not in {staff_key(n) for n in policy[4]} and
            row.source=="label" and row.score>=.88 and row.message.status not in ("OCR_PARTIAL","SKU_UNCERTAIN")
            and not out["uncertain25"])
        r=s["rows"].get(str(g),{})
        pending=r.get("anchor")
        active=r.get("state") in ("等待人工","待内部回读","待回群复核","待原群回读")
        def send(op,a):
            if stamp-last["sent"]<7:return
            last["sent"]=stamp
            try:self.q.call(op,dict(window=s["window"],anchor=a,room=g,revision=policy[2]))
            except (ValueError,OSError):pass
        anchor=last["candidate"]
        if pending and active and (not good or anchor!=pending):
            send("dutyStop",pending)
        elif good and anchor:
            if not r.get("alertRef") and pending!=anchor:
                send("dutyNew",anchor)
            elif pending==anchor and r["state"] in ("等待人工","待回群复核") and r["due"]<=s["now"]:
                send("dutyCheck",anchor)
            elif pending==anchor and r["state"]=="待原群回读" and task and task["room"]==g and task.get("duty"):
                x=task["duty"]
                return v,(x["group"]==policy[0] and x["revision"]==policy[2] and x["anchor"]==anchor and x["window"]==s["window"])
        return v,False


def query_for(name, attempt=0, peers=()):
    """Use literal substrings only. Search hints never participate in name proof."""
    separators = "-—－_ ·&+（）()【】"
    # A new directory may have only one supplier. Also learn recurring company
    # prefixes from independent names once the directory has filled out.
    others = set(peers) - {name}
    def common(part):
        if part.startswith("肆计包装"):
            return 4
        for n in range(min(len(part), 8), 2, -1):
            if part[n-1] not in separators and sum(x.startswith(part[:n]) for x in others) >= 2:
                return n
        return 0

    start = common(name)
    if start:
        if name[start:start+1] in ("一", "与", "和"):
            start += 1
        core = name[start:].lstrip(separators)
    else:
        parts = re.split(r"[-—－_ ·&+（）()【】]+", name, maxsplit=1)
        generic = r"(?:生产进度|生产|工作|进度)?(?:对接|通知|沟通|工作)?[0-9]*群"
        if len(parts) == 1 or common(parts[1]) or re.fullmatch(generic, parts[1]):
            core = parts[0]
        else:
            core = parts[1]
    core = core.strip(separators)
    if len(core) < 2:
        core = name

    def fit(text, limit=101):
        size = 0
        for i, c in enumerate(text):
            size += 8 if c.isascii() else 15
            if size > limit:
                text = text[:i]
                break
        return text.strip(separators)

    prefix = fit(name)
    # Prefer an uninterrupted, distinctive Chinese span. Do not stitch
    # across punctuation or Latin text: every hint must occur literally.
    chinese = re.findall(r"[\u3400-\u9fff]{2,}", core)
    if not chinese or all(part in ("对接群","通知群","工作群") for part in chinese):
        chinese = [part for part in re.findall(r"[\u3400-\u9fff]{2,}", name) if not common(part) and part not in ("对接群","通知群","工作群")]
    first = core[:4] if core != name else prefix
    if chinese:
        span = max(chinese, key=lambda part: (
            not common(part), -sum(part in other for other in others), len(part)))
        stem = span.removesuffix("对接群")
        if len(stem) >= 2:
            span = stem
        first = span[:4] if core != name or span != name else prefix
    # Keep a distinctive supplier prefix across the separator when followed
    # by a shared company name. Leave room for a fallback on narrow fields.
    if not start and len(parts) == 2 and common(parts[1]):
        first = fit(name[:len(name)-len(parts[1])+3], 114)
    tail = core.removesuffix("群")[-4:]
    options = []
    for term in (first, core, tail, core[1:5], core[:3], core[-3:], core[:2], core[-2:],
                 name[-4:], name[1:6], prefix, name[:2], name[-2:], core[:1], core[-1:]):
        term = fit(term, 114 if term == first else 101)
        if term and term not in options:
            options.append(term)
    return options[attempt % len(options)] if options else name[:1]


def group_header(px,reader):
    if single(reader,px,Box(80,63,147,89),"群聊",.90):
        return 76
    # A contacts section can precede groups. Never infer a category from
    # the icon, a query, or a member count by itself.
    hits=reader.read(px,Box(81,63,135,330))
    for word in hits:
        if word.text.strip()!="群聊" or word.score<.94 or not 85<=word.box.left<=98:continue
        y=int(word.box.center[1])
        if 76<=y<=325 and single(reader,px,Box(81,y-13,147,y+13),"群聊",.93):
            return y
    return None

def pure_name(label):
    text = "".join(unicodedata.normalize("NFKC", label).casefold().split())
    text = re.sub(r"(?:外部(?:群)?|\([0-9]+\))+$", "", text)
    return re.sub(r"[-—–_·]", "", text)


def group_similarity(label, target):
    actual, expected = pure_name(label), pure_name(target)
    # Even a single different ordinal can pass 90% on a long title.
    ordinal = r"[0-9]+|[一二三四五六七八九十]+(?=群)"
    if ("…" in label or "..." in actual or not expected
            or re.findall(ordinal, actual) != re.findall(ordinal, expected)):
        return 0.
    return SequenceMatcher(None, actual, expected, autojunk=False).ratio()


def similar_group(label, target):
    return group_similarity(label, target) >= .90


def dropdown_title(line):
    # The clock/shortcut moves left of x=385 on narrow rows. A clock can
    # follow the badge in the same detector span. Never drop a bare number.
    text = "".join(w.text.strip() for w in line)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?i)(?:昨天|前天|[0-9]{1,2}:[0-9]{2}|(?:ctr[li]|alt)\s*\+?\s*[0-9])$", "", text)
    # The group and member count sometimes share one span, clipped at
    # the closing parenthesis. Only repair that case at the external badge.
    return re.sub(r"\(\s*[0-9]+\s*\)?\s*外部$", "", text)


def supplier_core(text):
    # Keep the complete supplier, including Latin letters. A one-character
    # difference in the supplier alone can still score over 90% overall.
    text = pure_name(text)
    text = re.sub(r"^肆计包装[一与和]?", "", text)
    return re.sub(r"肆计包装.*$|(?:对接|通知|沟通|工作)群$", "", text)


def isolated_title(px, reader, cy):
    """Read the first ink run separately from member counts and right-side shortcuts."""
    y = int(cy)
    tile = px[y-10:y+11, 135:]
    cols = np.flatnonzero((tile.min(2) < 185).any(0)) + 135
    if not len(cols) or not 138 <= cols[0] <= 155:
        return None
    gaps = np.flatnonzero(np.diff(cols) > 7)
    if not len(gaps):
        return None
    end = int(cols[gaps[0]])
    if end - cols[0] < 24:
        return None
    words = reader.read(px, Box(int(cols[0])-4, y-13, end+5, y+14), single_line=True)
    if len(words) == 1 and words[0].score >= .90:
        return words[0]
    return None


def confirmed_result(px, reader, name, selection, peers=()):
    """Only the dropdown may use a unique truncated prefix. Title proof stays strict."""
    header = group_header(px, reader)
    lines = []
    selection.update(section_y=header, rows=0, best=0, lines=lines)
    if not group_name(name) or header is None:
        return "no_section", None
    expected = pure_name(name)
    hits = []
    fallback = None
    core = supplier_core(name)
    for y in range(header + 45, px.shape[0] - 22, 64):
        section = reader.read(px, Box(81, y-32, px.shape[1]-2, y+23))
        if any(word.box.left < 110 and word.text.strip() in
               ("联系人", "聊天记录", "文件", "公众号", "小程序", "群聊") for word in section):
            break
        words = [w for w in section if w.box.left >= 132]
        info = dict(y=y, right=0, truncated=False, score=0, reason="empty")
        lines.append(info)
        if not words:
            continue
        # The title moves up on two-line rows. Ignore the grey subtitle.
        top = min(w.box.center[1] for w in words)
        line = sorted((w for w in words if w.box.center[1]-top <= 10), key=lambda w:w.box.left)
        right = max(w.box.right for w in line)
        label = dropdown_title(line)
        if "进入全局搜索" in label or label in ("联系人", "聊天记录"):
            info["reason"] = "end"
            break
        score = group_similarity(label, name)
        # Never let a crop hide a conflicting group number or a truncation.
        if 0 < score < .90:
            isolated = isolated_title(px, reader, top)
            if isolated is not None and group_similarity(isolated.text, name) > score:
                label = isolated.text
                score = group_similarity(label, name)
                info["isolated"] = True
        actual = pure_name(label)
        truncated = actual.endswith("...")
        reason = "different"
        if truncated:
            prefix = actual.rstrip(".")
            # Reject hidden group numbers and prefixes shared by known peers.
            unique = not any(p != name and pure_name(p).startswith(prefix) for p in peers)
            if (len(prefix) >= 6 and expected.startswith(prefix) and unique
                    and not re.search(r"[0-9]|[一二三四五六七八九十]+(?=群)", expected[len(prefix):])
                    and min((w.score for w in line if pure_name(w.text)), default=0) >= .90):
                score = 1.
            else:
                reason = "prefix"
        elif actual != expected and (not core or supplier_core(label) != core):
            score, reason = 0., "supplier"
        selection["rows"] += 1
        selection["best"] = max(selection["best"], int(100*score))
        info.update(y=int(top), right=int(right), truncated=truncated,
                    spans=[[int(w.box.left), int(w.box.right), len(w.text), int(100*w.score)] for w in line[:8]],
                    score=int(100*score), reason="hit" if score >= .90 else reason)
        box = Box(142, int(top)-10, 167, int(top)+11)
        if .81 <= score < .90:
            fallback = (info, box)
        if score >= .90:
            hits.append(box)
            selection["matches"] = len(hits)
            if len(hits) > 1:
                return "multiple", None
    # 9/11 characters survive two recognition errors in the shared suffix.
    # Decide only after scanning the entire group section.
    if fallback and selection["rows"] == 1:
        info, box = fallback
        info["reason"] = "unique"
        selection["matches"] = 1
        return "result", box
    return ("result", hits[0]) if hits else ("no_match", None)
