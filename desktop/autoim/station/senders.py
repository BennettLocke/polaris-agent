"""Per-bubble display name evidence. Never infer identities across rows or groups."""
from dataclasses import dataclass,is_dataclass,replace
from copy import copy
import re
import unicodedata
import numpy as np
import watch as w


@dataclass(frozen=True)
class Attributed:
    message:object
    media_pixels:object
    source:str
    suffix:str=""
    score:float=0.


def name_parts(text):
    name=unicodedata.normalize("NFKC",text).strip()
    suffix=""
    if re.search(r"@\s*微信$",name):
        suffix="微信"
        name=name[:name.rindex("@")].strip()
    if not 1<=len(name)<=40 or not any(c.isalpha() for c in name):return "",""
    if name.startswith("@") or "..." in name or any(ch in name for ch in "\n\r\t"):return "",""
    if name in ("昨天","今天","以下为新消息","查看更多消息"):return "",""
    return name,suffix


def strip_box(px,region,b,previous):
    top=max(region.top,previous,b.top-25)
    left=max(region.left,b.left-5)
    right=min(region.right-8,b.left+330)
    if right<=left or b.top-top<14 or abs(b.left-region.left)>30:return
    ink=px[top:b.top-2,left:right].min(axis=2)<184
    yy,xx=np.where(ink)
    if len(xx)<16:return
    start,end=int(xx.min()),int(xx.max())
    high,low=int(yy.min()),int(yy.max())
    if not (start<=13 and end<ink.shape[1]-2 and 7<=low-high<=19 and 2<=b.top-top-low<=14):return
    # A separated second label, such as a centred time, must not join a nickname.
    cols=np.flatnonzero(ink.any(axis=0))
    if len(cols)>1 and np.diff(cols).max()>17:return
    return w.Box(max(left,left+start-3),max(top,top+high-3),min(right,left+end+5),min(b.top-2,top+low+4))


def attach_senders(px,region,items,reader):
    result=[]
    previous=region.top
    cache={}
    for item in items:
        m=item.message
        name=suffix=""
        score=0.
        source="self" if m.direction=="OUTBOUND" else "unknown"
        if m.direction=="INBOUND":
            roi=strip_box(px,region,m.box,previous)
            if roi:
                key=w.token(roi.crop(px))
                if key not in cache:cache[key]=reader.read(px,roi,single_line=True)
                words=cache[key]
                if len(words)==1 and words[0].score>=.79:
                    name,suffix=name_parts(words[0].text)
                    if name:source,score="label",round(float(words[0].score),3)
                if not name and m.sender_name:
                    name,suffix=name_parts(m.sender_name)
                    if name:source="layout"
        if is_dataclass(m):m=replace(m,sender_name=name)
        else:
            m=copy(m)
            m.sender_name=name
        result.append(Attributed(m,item.media_pixels,source,suffix,score))
        previous=max(previous,m.box.bottom)
    return result
