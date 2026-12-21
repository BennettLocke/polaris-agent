"""Two test groups only. All samples stay in process memory. Emit aggregate counts."""
import sys


def offline(event, args):
    if (event.startswith("socket.") and event != "socket.__new__") or event in (
            "subprocess.Popen", "os.system", "os.startfile"):
        raise PermissionError("offline")


sys.addaudithook(offline)
from dataclasses import replace
from pathlib import Path
import hashlib
import json
import re
import time
import unicodedata
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autoim.wecom.visual_layout import Box, VisualThresholds, detect_scroll_thumb, _find_seam
from autoim.wecom.visual_messages import (Container, analyze_messages, find_containers,
                                        VisibleMessageObservation)
from autoim.wecom.visual_ocr import LocalTextRecognizer
from autoim_parts import (MonitoredMessage, _group_senders, _motion, _message_match,
                          _thumbnail, unread_badges)

cv2.setNumThreads(1)
GROUPS = ("北极星测试群", "北极星测试群2")
TITLE = Box(316, 19, 620, 54)
CHAT = Box(311, 81, 918, 550)
LIST = Box(60,64,306,758)
CROPS = (Box(307,18,923,557), LIST)
LENGTH = sum(b.width*b.height*4 for b in CROPS)
LIMITS = VisualThresholds()


def unpack(buf):
    if len(buf) != LENGTH:
        return None
    px = np.zeros((760,1080,3),np.uint8)
    offset = 0
    for b in CROPS:
        n = b.width*b.height*4
        b.crop(px)[:] = np.frombuffer(buf,np.uint8,n,offset).reshape(b.height,b.width,4)[:,:,:3]
        offset += n
    return px


def boundaries(px):
    # Find the lower edge of either a compact internal header or an external header.
    if px is None or px.shape != (760,1080,3):
        return 0,0
    header,_=_find_seam(px[:,335:896],56/760,93/760,False,LIMITS)
    b = px[:,:,0].astype(np.int16)
    def seam(band):
        vals = np.median(band,axis=1)
        return 215 <= min(vals) < 244 and max(vals)-min(vals) >= 9
    checks=(header is not None and 57<=header<=91 and seam(b[header-2:header+3,335:890]),
            seam(b[549:554,361:876]),seam(b[105:532,307:313].T),seam(b[105:532,917:922].T))
    return sum(int(ok)<<i for i,ok in enumerate(checks)),int(header or 0)


def layout(px):
    return boundaries(px)[0]==15


def clean(s):
    return "".join(unicodedata.normalize("NFKC",s).split())


def group(s,score):
    s = clean(s)
    return GROUPS.index(s)+1 if score>=.85 and s in GROUPS else 0


def badges(px, reader, active):
    # Restrict OCR to a badge row matching the selected test group's five-character prefix.
    # No preview lines are read. No navigation. A dot is not an exact unread count.
    dots = unread_badges(px,LIST,1.,LIMITS.badge_red_delta)
    if not dots:
        return 0
    blue,green,red = px.astype(np.int16).transpose(2,0,1)
    strip = ((blue-red>80)&(blue-green>30)&(blue>210))[64:758,124:290]
    rows = np.flatnonzero(strip.sum(axis=1)>80)+64
    if not 52 <= len(rows) <= 69 or rows[-1]-rows[0] > 69:
        return 0
    top = int(rows[0])
    large = rows[-1]-rows[0]>=65
    x0,y0,unit=(136,top+17,15) if large else (128,top+16,13)
    ref = red[y0:y0+unit-1,x0:x0+unit*5].astype(np.float32)
    if ref.std()<30:
        return 0
    target = 3-active
    for dot in dots:
        x,y = dot.box.center
        if dot.edge or abs(x-114)>6 or y>726 or top<=y<=top+63:
            continue
        tile = (255-red[y-3:y+22,124:224]).astype(np.float32)
        match = cv2.matchTemplate(tile,ref,cv2.TM_CCOEFF_NORMED)
        _,confidence,_,(dx,dy) = cv2.minMaxLoc(match)
        if confidence < .61:
            continue
        left = 124+dx
        first = y-3+dy
        end = left+unit*6+(unit+1)//2
        for margin in (10,5,1):
            region = Box(left-3,first-4,end+margin,first+unit+3)
            words = reader.read(px,region,single_line=True)
            if len(words)==1 and group(words[0].text,words[0].score)==target:
                return target
    return 0


def matched(a,b):
    if a.message.kind==b.message.kind=="IMAGE_CANDIDATE":
        a=replace(a,message=replace(a.message,kind="IMAGE"))
        b=replace(b,message=replace(b.message,kind="IMAGE"))
    return _message_match(a,b)


def overlap(before,after):
    if not all(matched(x,y) for x,y in zip(before[1:],after[1:])):
        return False
    a,b=before[0],after[0]
    if matched(a,b):
        return True
    # Only the topmost nickname can scroll out while the entire bubble is still visible.
    # Require two other exact anchors, matching text and direction, and upward motion.
    # Never fill in a sender or merge differing visible names.
    return bool(len(before)>=3 and a.message.direction=="INBOUND" and a.message.kind=="TEXT"
                and a.message.sender_name and not b.message.sender_name and b.message.text
                and b.message.box.top<=CHAT.top+32 and a.message.box.top-b.message.box.top>7
                and _message_match(MonitoredMessage(replace(a.message,sender_name="")),b))


class Track:
    """A lost anchor is a gap. Never equate a rebind, a scroll or an unread badge with delivery."""
    def __init__(self):
        self.active = 0
        self.before = []

    def update(self,active,items,away=False):
        old = self.before if self.active==active else []
        self.active = active
        self.before = [] if away else items
        if away:
            return "scroll",[]
        if not old:
            return "base",[]
        if not items:
            return "gap",[]
        overlaps = [k for k in range(1,min(len(old),len(items))+1)
                    if overlap(old[-k:],items[:k])]
        if not overlaps:
            return "gap",[]
        n = max(overlaps)
        motion = _motion(old[-n:],items[:n],CHAT)
        if motion is None or motion>7:
            return "gap",[]
        if n==len(items):
            return ("same" if n==len(old) else "gap"),[]
        if n < min(2,len(old)) or (len(overlaps)>1 and n<len(old)):
            return "gap",[]
        tail = items[n:]
        if any(el.message.box.top < items[i-1].message.box.bottom-4
               for i,el in enumerate(tail,n)):
            return "gap",[]
        # Automatic follow and manual scroll are visually similar. Keep separate counters.
        return ("shift" if n<len(old) or motion < -7 else "append"),tail


def metrics(items):
    ms = [x.message for x in items]
    texts = [m for m in ms if m.kind=="TEXT"]
    received = [m for m in texts if m.direction=="INBOUND"]
    keys = [clean(m.text) for m in received]
    result = {
        "count":len(ms),"in":sum(m.direction=="INBOUND" for m in ms),
        "out":sum(m.direction=="OUTBOUND" for m in ms),
        "named":sum(bool(m.sender_name) and m.direction=="INBOUND" for m in ms),
        "mention":sum(m.method=="AT_GAP" or bool(re.search(r"(?<!\w)@北极星(?=$|[\s,，。!！:：])",
                        unicodedata.normalize("NFKC",m.text))) for m in received),
        "multi":sum("\n" in m.text for m in texts),
        "long":sum(len(m.text)>=80 or m.text.count("\n")>=3 for m in texts),
        "longLines":max([len(m.text.splitlines()) for m in texts]+[0]),
        "longMarks":sum("长文开始" in clean(m.text) and "长文结束" in clean(m.text) for m in texts),
        "file":sum(m.kind.startswith("FILE") for m in ms),
        "image":sum(m.kind.startswith("IMAGE") for m in ms),
        "imageHint":sum(m.kind=="IMAGE_CANDIDATE" for m in ms),
        "complex":sum(m.kind=="COMPLEX_CANDIDATE" for m in ms),
        "unknown":sum(m.kind=="UNKNOWN" or m.direction=="UNKNOWN" for m in ms),
        "short":sum(bool(re.fullmatch(r"\d{1,4}",s)) for s in keys),
        "one":keys.count("1"),"repeat":sum(bool(a) and a==b for a,b in zip(keys,keys[1:])),
        "sample13":keys.count("北极星分群测试13"),
        "sample11":keys.count("北极星连续测试11"),"sample12":keys.count("北极星连续测试12"),
        "lines":sum(s=="第一行测试第二行测试" for s in keys),
        "atText":sum("@北极星" in s for s in keys),
        "atGap":sum(m.method=="AT_GAP" for m in received),
        "right":sum(m.direction=="OUTBOUND" and clean(m.text)=="北极星右侧测试" for m in texts),
        "quoteText":sum("引用测试" in clean(m.text) for m in ms),
    }
    for k in range(1,9):
        result["tag"+str(k)] = keys.count("北极星只读测试%02d"%k)
    return result


def retry_line(px,reader,m):
    b=m.box
    if (m.kind!="UNKNOWN" or m.direction=="UNKNOWN" or m.viewport_limit
            or m.status!="OCR_UNCERTAIN" or not 19<=b.height<=46 or not 16<=b.width<=390):
        return m
    line=reader.read(px,b,single_line=True)
    if len(line)==1:
        val=clean(line[0].text)
        digits=bool(re.fullmatch(r"\d{1,4}",val))
        if ((digits and line[0].score>=.70)
                or (2<=len(val)<=32 and line[0].score>=.83 and any(c.isalpha() for c in val))):
            return replace(m,kind="TEXT",text=line[0].text,method="SINGLE_LINE")
    return m


def has_space_after_mention(px,m):
    # A visible separator is a cue only. It is never a verified mention event.
    s=clean(m.text)
    if not (m.kind=="TEXT" and m.direction=="INBOUND" and s.startswith("@北极星")
            and len(s)>4 and 26<=m.box.height<=42 and "\n" not in m.text):
        return False
    tile=m.box.crop(px)[4:-4]
    ink=np.flatnonzero((tile.min(2)<150).any(axis=0))
    # At 17px the fourth glyph ends at column 67. Require the same
    # visible separator, allowing the larger offset only on taller rows.
    end=70 if m.box.height>=35 else 66
    return bool(len(ink)>12 and any(5<=b-a-1<=15 and 48<=a-ink[0]<=end
                                    for a,b in zip(ink,ink[1:])))


def artwork_containers(px,region,containers):
    # A white-backed design can split into several colour regions under the normal
    # foreground threshold. Require a contiguous, chat-aligned rectangle.
    tile=region.crop(px)
    chroma=np.ptp(tile,axis=2)
    # Compressed preview seams may be off-white. Keep the cutoff above
    # the surrounding chat background, never merge by colour alone.
    paper=max(251,int(np.median(tile[::4,:6].min(2)))+2)
    mask=((chroma>44)|(tile.min(2)>=paper)).astype(np.uint8)
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    outlines,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    result=list(containers)
    art=set()
    for c in outlines:
        x,y,width,height=cv2.boundingRect(c)
        if not (80<=width<=min(740,region.width-25) and 80<=height<=1050 and y>3 and y+height<region.height-3
                and cv2.contourArea(c)>=width*height*.86):
            continue
        b=Box(x,y,x+width,y+height).offset(region.left,region.top)
        if min(abs(b.left-region.left-16),abs(b.right-region.right+15))>8:
            continue
        patch=b.crop(px)
        vivid=float(np.mean(np.ptp(patch,axis=2)>50))
        white=float(np.mean(patch.min(2)>=paper))
        if vivid<.23 or white<.06 or vivid+white<.75:
            continue
        inside=[item for item in result if b.contains(item.box.center)]
        if any(item.clipped or item.box.left<b.left-4 or item.box.right>b.right+4
                             or item.box.top<b.top-4 or item.box.bottom>b.bottom+4 for item in inside):
            continue
        result=[item for item in result if item not in inside]
        result.append(Container(b,False,source="Flat artwork candidate"))
        art.add(b)
    return tuple(sorted(result,key=lambda item:item.box.top)),art


def image_candidate(px,m):
    """Keep photo-like, smooth media separate from confirmed AutoIM image classifications."""
    b=m.box
    if (m.direction=="UNKNOWN" or m.kind!="UNKNOWN" or m.viewport_limit
            or min(b.width,b.height)<80 or max(b.width,b.height)>410 or m.file):
        return False
    inner=b.crop(px)[4:-4,4:-4]
    scaled=cv2.resize(inner,(72,72),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(scaled,cv2.COLOR_BGR2GRAY)
    blocks=gray.reshape(6,12,6,12).transpose(0,2,1,3)
    textured=float(np.mean(blocks.std(axis=(2,3))>10))
    spread=float(np.percentile(gray,90)-np.percentile(gray,10))
    colors=np.ptp(scaled,axis=2)
    histogram=np.bincount((gray//8).ravel(),minlength=32)
    return bool((textured>.40 and spread>36 and np.mean(colors>24)>.14
                and histogram.max()/gray.size<.57 and len(m.ocr_spans)<4)
                or (np.mean(colors>55)>.50 and len(m.ocr_spans)<3))


def text_blocks(px,region,minimum=95):
    """Find WeCom's solid, left/right aligned bubbles even beyond 85% viewport height."""
    tile=region.crop(px)
    for ink,left in (((235,231,228),True),((255,226,200),False)):
        mask=cv2.inRange(tile,tuple(v-4 for v in ink),tuple(min(255,v+4) for v in ink))
        for c in cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            if h<minimum or w<65 or abs((x if left else region.width-x-w)-16)>6:continue
            if cv2.contourArea(c)<.90*w*h or mask[y:y+h,x:x+w].mean()<96:continue
            if min(mask[y+6:y+h-6,x+3].mean(),mask[y+6:y+h-6,x+w-4].mean())<205:continue
            yield Box(x,y,x+w,y+h).offset(region.left,region.top),left


def read_bands(px,reader,region):
    # Each line belongs to one core. The margins let the detector see both
    # sides of a line at a join. Read no pixels outside the validated chat.
    if region.height<850:
        return reader.read(px,region)
    lines=[]
    for y in range(region.top,region.bottom,580):
        band=Box(region.left,max(region.top,y-48),region.right,min(region.bottom,y+628))
        for s in reader.read(px,band):
            if y<=s.box.center[1]<y+580 and not any(
                    abs(s.box.center[1]-q.box.center[1])<=5 and
                    abs(s.box.left-q.box.left)<16 and clean(s.text)==clean(q.text) for q in lines[-6:]):
                lines.append(s)
    return tuple(lines)


def body_scan(px,reader,b,minimum=3):
    # Recognise one complete bubble as a sequence of physical lines.
    tile=b.crop(px)
    ink=(tile[4:-4,5:-5].min(axis=2)<160).sum(axis=1)>=2
    runs=np.flatnonzero(np.diff(np.r_[False,ink,False].astype(np.int8))).reshape(-1,2)
    rows=[]
    for a,z in runs:
        if rows and a-rows[-1][1]<=3:rows[-1][1]=z
        else:rows.append([a,z])
    rows=[(a,z) for a,z in rows if z-a>=6]
    if not minimum<=len(rows)<=180 or any(z-a>34 for a,z in rows):return ()
    out=[]
    for a,z in rows:
        rect=Box(b.left+3,b.top+int(a)+1,b.right-3,min(b.bottom,b.top+int(z)+7))
        words=reader.read(px,rect,single_line=True)
        if len(words)!=1 or words[0].score<.69:return ()
        out.append(words[0])
    return tuple(out)


def boxed_message(b,left,kind,spans,method,name=""):
    return VisibleMessageObservation(0,b,"INBOUND" if left else "OUTBOUND",kind,
            "\n".join(s.text for s in spans),"",None,None,"CANDIDATE",(method,),tuple(spans),
            sender_name=name,method=method)


def recover_envelopes(px,region,boxes,art):
    # AutoIM may prefer the nested blue mention chip to its enclosing grey bubble.
    # Restore only a complete, solid, inbound outline, never union neighbouring text.
    candidates=[c for c in boxes if not c.clipped and 16<=c.box.height<=32 and
                40<=c.box.width<=128 and 18<=c.box.left-region.left<=38]
    if not candidates:return boxes,set()
    restored={}
    for outer,left in text_blocks(px,region,minimum=27):
        if not left or outer in art or outer.height>94:continue
        inside=[c for c in boxes if outer.contains(c.box.center)]
        if len(inside)!=1 or inside[0] not in candidates:continue
        c=inside[0]
        b=c.box
        if (5<=b.left-outer.left<=17 and 3<=b.top-outer.top<=13 and
                outer.right-b.right>=5 and outer.bottom-b.bottom>=3 and
                outer.top>region.top+2 and outer.bottom<region.bottom-2):
            restored[b]=outer
    return tuple(Container(restored[c.box],False) if c.box in restored else c
                 for c in boxes),set(restored.values())


CODE_HINT=re.compile(r'(?:S[JІI1L]|5J)[0-9OIL]{2,}',re.I)
EXACT_CODE=re.compile(r'(?<![A-Z0-9])SJ[0-9]{3,6}(?![A-Z0-9])')


def check_text(px,reader,m,expanded,diag):
    if m.direction!='INBOUND' or m.kind!='TEXT' or m.file:return m
    box=m.box
    original=clean(m.text)
    narrow=original=='@北极星' and box.width>116
    code=bool(CODE_HINT.search(original))
    # A genuine isolated @ is a short bubble. Never discard following text
    # merely because the first OCR pass returned a valid mention.
    short=26<=box.height<=46
    suspect=short and original.startswith('@北极星') and box.width>len(original)*20+46
    if not (expanded or narrow or code or suspect):return m
    def hold(reason):
        diag['ocrHold']+=1
        return replace(m,status=reason)
    def rescan(pad):
        if not short:
            spans=body_scan(px,reader,box,minimum=2)
        else:
            rect=Box(box.left+pad,box.top+pad+1,box.right-pad,box.bottom-pad-1)
            spans=reader.read(px,rect,single_line=True)
            if len(spans)!=1:return None
        if not spans or min(x.score for x in spans)<.86:return None
        return '\n'.join(s.text for s in spans),tuple(spans)
    diag['bodyRetry']+=1
    other=rescan(4)
    if narrow or (suspect and not code and (not other or clean(other[0])!=original)) or (
            expanded and not original.startswith('@北极星')):
        if (not other or not clean(other[0]).startswith('@北极星') or
                len(clean(other[0]))<=len(original) or
                not clean(other[0]).startswith(original)):
            return hold('OCR_PARTIAL')
        extra=rescan(6)
        if not extra or clean(other[0])!=clean(extra[0]):return hold('OCR_PARTIAL')
        m=replace(m,text=other[0],ocr_spans=other[1],method='BODY_RECHECK',status='CANDIDATE')
        original=clean(m.text)
        code=bool(CODE_HINT.search(original))
        other=extra
    elif expanded and (not other or clean(other[0])!=original):
        # Don't turn a different SKU, missing negation or truncated request into a reply.
        if not code:return hold('OCR_PARTIAL')
    if code:
        codes=EXACT_CODE.findall(original.upper())
        if len(codes)!=1:return hold('SKU_UNCERTAIN')
        for pad in (4,6):
            candidate=other if pad==4 else rescan(pad)
            if candidate is None:continue
            text=clean(candidate[0]).upper()
            values=EXACT_CODE.findall(text)
            if values and values!=codes:return hold('SKU_UNCERTAIN')
            if values==codes and text==original.upper():
                diag['skuChecked']+=1
                break
        else:return hold('SKU_UNCERTAIN')
    return m


def read_chat(px, reader, region=CHAT):
    containers = find_containers(px,region,1.,LIMITS)
    containers,art=artwork_containers(px,region,containers)
    containers,expanded=recover_envelopes(px,region,containers,art)
    words = read_bands(px,reader,region)
    anchors=Box(region.left+16,region.top,region.right-15,region.bottom).relative(px.shape[1],px.shape[0])
    calib={k:anchors for k in ("left_anchor","right_anchor")}
    analysis = analyze_messages(px,region,containers,words,1.,calib,LIMITS,page_verified=True)
    ms,ledger = _group_senders(analysis.messages,analysis.dispositions,1.,LIMITS.text_score)
    result=[]
    diag={"cut":0,"noDir":0,"unknownKind":0,"rawAt":0,"plainAt":0,"retry":0}
    diag.update(atExpanded=len(expanded),bodyRetry=0,skuChecked=0,ocrHold=0)
    diag["rawAt"]=sum("@北极星" in clean(s.text) for s in words)
    diag["plainAt"]=sum("北极星" in clean(s.text) and "请核对" in clean(s.text) for s in words)
    for index,m in enumerate(ms):
        b = m.box
        if m.viewport_limit or b.top<=region.top+2 or b.bottom>=region.bottom-2:
            diag["cut"]+=1
            continue
        if m.direction=="INBOUND" and not m.sender_name:
            # Upstream excludes parentheses and long display names. Match one adjacent label only.
            prev = ms[index-1].box.bottom if index else region.top
            names = [i.span for i in ledger if i.kind=="UNASSIGNED" and i.span.score>=.70
                     and i.span.box.top>=prev and 1<=b.top-i.span.box.bottom<=14
                     and abs(b.left-i.span.box.left)<=10 and i.span.box.width<=270
                     and 1<=len(i.span.text)<=40 and any(c.isalpha() for c in i.span.text)
                     and not any(other.box.contains(i.span.box.center) for other in ms)]
            if len(names)==1:
                m=replace(m,sender_name=names[0].text)
        m=retry_line(px,reader,m)
        if (b in art and m.kind in ("UNKNOWN","TEXT") and m.file is None and m.direction!="UNKNOWN"):
            m=replace(m,kind="IMAGE_CANDIDATE",text="",method="ARTWORK_HINT")
        elif image_candidate(px,m):
            m=replace(m,kind="IMAGE_CANDIDATE",text="",method="TEXTURE_HINT")
        diag["retry"]+=int(m.method=="SINGLE_LINE")
        m=check_text(px,reader,m,b in expanded,diag)
        if has_space_after_mention(px,m):
            m=replace(m,method="AT_GAP")
        if m.direction=="UNKNOWN" or m.kind=="UNKNOWN":
            diag["noDir"]+=int(m.direction=="UNKNOWN")
            diag["unknownKind"]+=int(m.kind=="UNKNOWN")
            continue
        media = _thumbnail(px,b,(32,32)) if m.kind in ("IMAGE","IMAGE_CANDIDATE") else None
        result.append(MonitoredMessage(m,media))
    # Recover confirmed artwork if upstream split it or rejected it as a card.
    for b in art:
        contained=[x for x in result if b.contains(x.message.box.center)]
        if any(x.message.file or x.message.kind=="COMPLEX_CANDIDATE" for x in contained):continue
        if len(contained)==1 and contained[0].message.kind.startswith("IMAGE"):continue
        result=[x for x in result if not b.contains(x.message.box.center)]
        msg=boxed_message(b,b.left-region.left<26,"IMAGE_CANDIDATE",(),"ARTWORK_HINT")
        result.append(MonitoredMessage(msg,_thumbnail(px,b,(32,32))))
    diag.update(longBoxes=0,longCut=0,longRetry=0)
    for b,left in text_blocks(px,region):
        if any(q.contains(b.center) for q in art):continue
        contained=[x for x in result if b.contains(x.message.box.center)]
        if any(x.message.kind!="TEXT" for x in contained):continue
        if b.top<=region.top+2 or b.bottom>=region.bottom-2:
            result=[x for x in result if not b.contains(x.message.box.center)]
            diag["longCut"]+=1
            continue
        spans=[s for s in words if b.contains(s.box.center)]
        if len(spans)<3 or any(s.score<.72 for s in spans) or max(
                [s.box.top-q.box.bottom for q,s in zip(spans,spans[1:])]+[spans[0].box.top-b.top,b.bottom-spans[-1].box.bottom])>31:
            spans=body_scan(px,reader,b)
            diag["longRetry"]+=1
        if len(spans)<3:continue
        from autoim.wecom.visual_ocr import text_lines
        body="\n".join(text_lines(tuple(spans)))
        if len(body.splitlines())<3:continue
        name=contained[0].message.sender_name if contained else ""
        result=[x for x in result if not b.contains(x.message.box.center)]
        msg=boxed_message(b,left,"TEXT",spans,"LONG_BUBBLE",name)
        result.append(MonitoredMessage(replace(msg,text=body)))
        diag["longBoxes"]+=1
    result.sort(key=lambda x:x.message.box.top)
    thumb = detect_scroll_thumb(px,region,1.)
    return result, bool(thumb and region.bottom-thumb.bottom > 22), max(0,len(ms)-len(result)),diag


def preview(items):
    lines=[]
    labels={"FILE":"文件","FILE_CANDIDATE":"疑似文件","IMAGE":"图片","IMAGE_CANDIDATE":"疑似图片","IMAGE_PLACEHOLDER":"图片占位",
            "COMPLEX_CANDIDATE":"疑似引用或卡片","EMOJI":"表情","TEXT":"文字"}
    for e in items[-5:]:
        m=e.message
        who = ("收 · "+(m.sender_name or "昵称未确认")) if m.direction=="INBOUND" else "发 · 右侧"
        text = " ".join(m.text.split())[:58]
        lines.append(who[:26]+"  ["+labels.get(m.kind,"卡片")+"] "+text)
    return "\r\n".join(lines)


def token(crop):
    return hashlib.sha256(crop.tobytes()).digest()


class Reader:
    def __init__(self,ocr):
        self.ocr=ocr
        self.reset()

    def reset(self):
        self.track=Track()
        self.title_key=self.chat_key=self.list_key=None
        self.active=self.dot=0
        self.items=[]
        self.diag={}
        self.skip=0

    def sample(self,px):
        start=time.perf_counter()
        mask,top=boundaries(px)
        if mask!=15:
            self.reset()
            missing="、".join(label for i,label in enumerate(("标题下沿","输入框上沿","会话栏","成员栏"))
                             if not mask&(1<<i))
            return {"state":"layout","visible":{"seams":mask,"header":top},
                    "local":"未能核实"+missing+"，已停读。请保持主窗口无遮挡。"}
        region=replace(CHAT,top=top+2)
        header=(top,token(TITLE.crop(px)))
        if header!=self.title_key:
            self.reset()
            spans=self.ocr.read(px,TITLE)
            self.active=group(spans[0].text,spans[0].score) if len(spans)==1 else 0
            self.title_key=header
        if not self.active:
            return {"state":"title"}
        # Badges can change while the foreground group stays still.
        side=token(LIST.crop(px))
        if side!=self.list_key:
            self.dot=badges(px,self.ocr,self.active)
            self.list_key=side
        key=token(region.crop(px))
        kind,tail="idle",[]
        if key!=self.chat_key:
            self.items,away,self.skip,self.diag=read_chat(px,self.ocr,region)
            self.diag["header"]=top
            kind,tail=self.track.update(self.active,self.items,away)
            self.chat_key=key
        return {"state":kind,"group":self.active,"badge":self.dot,
                "ms":round((time.perf_counter()-start)*1000),"skipped":self.skip,
                "visible":dict(metrics(self.items),**self.diag),"delta":metrics(tail),"local":preview(self.items)}


def main():
    obs=Reader(LocalTextRecognizer())
    pipe=sys.stdin.buffer
    while True:
        buf=pipe.read(LENGTH)
        if len(buf)!=LENGTH:
            return
        try:
            output=obs.sample(unpack(buf))
        except Exception:
            obs.reset()
            output={"state":"error"}
        print(json.dumps(output,ensure_ascii=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
