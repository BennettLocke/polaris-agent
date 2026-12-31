"""AutoIM geometry for a freely arranged WeCom client. No window management."""
from dataclasses import dataclass
import struct
import time
import numpy as np
import cv2
import watch as w
from recovery import Recovery
from groups import Registry
from senders import attach_senders

Box=w.Box


@dataclass
class Frame:
    pixels: np.ndarray
    width: int
    height: int
    dpi: int
    scan: int=0
    returning: bool=False

    def physical(self,b):
        h,width=self.pixels.shape[:2]
        return [round(x*scale) for x,scale in zip((b.left,b.top,b.right,b.bottom),
               (self.width/width,self.height/h,self.width/width,self.height/h))]


@dataclass(frozen=True)
class Geometry:
    chat: Box
    title: Box
    listing: Box


def receive(pipe):
    head=pipe.read(16)
    if not head:
        return None
    if len(head)!=16:
        raise ValueError("frame")
    magic,width,h,dpi=struct.unpack("<4sIII",head)
    if ((magic!=b"WCA9" and not (magic[:3] in (b"WCU",b"WCD") and 49<=magic[-1]<=57)) or not 390<=width<=6000 or not 320<=h<=4000
            or width*h>16777216 or not 72<=dpi<=288):
        raise ValueError("geometry")
    raw=pipe.read(width*h*4)
    if len(raw)!=width*h*4:
        raise ValueError("frame size")
    px=np.frombuffer(raw,np.uint8).reshape(h,width,4)
    if dpi!=96:
        px=cv2.resize(px,(round(width*96/dpi),round(h*96/dpi)),interpolation=cv2.INTER_AREA)
    return Frame(cv2.cvtColor(px,cv2.COLOR_BGRA2BGR),width,h,dpi,0 if magic==b"WCA9" else magic[-1]-48,magic[2]==68)


def seam(px,lo,hi,vertical):
    n=px.shape[1 if vertical else 0]
    pos,_=w._find_seam(px,max(0,lo)/n,min(hi,n-1)/n,vertical,w.LIMITS)
    if pos is None:
        return None
    # The upstream median of derivative edges can be offset at fractional DPI.
    area=px if vertical else px.transpose(1,0,2)
    band=area[::max(1,len(area)//160),max(0,pos-4):pos+5,0]
    med=np.median(band,axis=0)
    if med.size<4 or med.max()-med.min()<7:
        return None
    candidates=[i for i,x in enumerate(med) if 196<=x<=246 and x<=med.min()+2]
    return max(0,pos-4)+min(candidates,key=lambda i:abs(i-4)) if candidates else None


@dataclass(frozen=True)
class Navigation:
    title: Box
    listing: Box


def layout_probe(frame):
    """No OCR, task selection, history reads or input while the breaker is open."""
    if frame.dpi != 96:
        return dict(state="scale", layoutMask=0)
    geometry, mask = locate_navigation(frame.pixels)
    return dict(state="restored" if geometry and mask == 15 else "layout", layoutMask=mask)


def locate(px):
    geo,mask=locate_navigation(px)
    return (geo if mask==15 else None),mask


def locate_navigation(px):
    """Partial geometry has no chat or editor coordinates and is search-only."""
    h,width=px.shape[:2]
    if h<480 or width<620:
        return None,0
    pane=px[108:h-45]
    left=seam(pane,194,min(width-340,590),True)
    if left is None:
        # A bubble spanning the viewport has a taller continuous edge than
        # most content. Only accept the single full-height divider valley.
        upper=min(width-340,590)
        strip=pane[::4,193:upper+2,0].astype(np.int16)
        band=strip[:,1:-1]
        valleys=(band>=195)&(band<=245)&(strip[:,:-2]-band>6)&(strip[:,2:]-band>6)
        hits=np.flatnonzero(valleys.mean(axis=0)>.82)
        if len(hits)!=1:return None,0
        left=194+int(hits[0])
    right=seam(pane,max(left+332,width-340),width-102,True)
    if right is None:
        # A collapsed members panel is safe only with a verified full-width input box.
        right=width
    if right-left<333:
        return None,1
    inner=px[:,left+34:right-34]
    # The sender label can begin a single row below the rule. Match the
    # full-width divider separately from local edges of glyphs and bubbles.
    strip=inner[54:106:1,::4].astype(np.int16)
    levels=strip[1:-1,:,0]
    dark=(levels>=205)&(levels<=244)&(np.ptp(strip[1:-1],axis=2)<18)
    line=(strip[:-2,:,0]-levels>=6)&(strip[2:,:,0]-levels>=1)
    candidates=np.flatnonzero(((dark&line).mean(1)>.83)&(np.std(levels,axis=1)<4))
    if not len(candidates):
        # A clipped photo can be darker than the divider below it. Require
        # both bare margins and the continuous neutral line across the chat.
        left_margin=px[54:106,left+3:left+13,0].astype(np.int16)
        right_margin=px[54:106,right-28:right-15,0].astype(np.int16)
        def ends(a):
            return ((a[:-2]-a[1:-1]>=6)&(a[2:]-a[1:-1]>=4)).mean(1)>.80
        candidates=np.flatnonzero(((dark&(strip[:-2,:,0]-levels>=6)).mean(1)>.92)
                                   &(np.std(levels,axis=1)<4)&ends(left_margin)&ends(right_margin))
    top=55+int(candidates[0]) if len(candidates)==1 else seam(inner,54,106,False)
    # A large image can dominate the strongest horizontal edge. Cross-check
    # the input's white interior and *both* vertical rails before accepting.
    lo=max(230,round(h*.36))
    bottom=seam(inner,lo,h-84,False)
    if bottom is None:
        band=inner[lo:h-84,::6]
        gray=((band.min(2)>193)&(band.max(2)<249)&(np.ptp(band,axis=2)<20))
        candidates=np.flatnonzero(gray.mean(1)>.91)
        for i in reversed(candidates):
            y=lo+int(i)
            if (np.mean(inner[y+1:y+6,::5].min(2)>249)>.93 and
                    np.mean(inner[y-4:y,::5].min(2)>249)<.45):
                bottom=y
                break
    mask=1
    if top is not None and 55<=top<=104:
        mask|=2
    if bottom is not None:
        # Check that the separator has white input surface below it, bounded on both sides.
        area=px[bottom+5:min(bottom+41,h),left+29:right-29]
        if area.size and np.mean(area.min(2)>=250)>.70:
            mask|=4
        for x in (left+17,right-17):
            rail=px[bottom+12:h-30,x-5:x+6,0]
            if rail.size==0 or np.min(np.median(rail,axis=0))>=248:
                break
        else:
            mask|=8
    title=Box(left+7,19,min(left+311,right-81),54)
    listing=Box(60,64,left-3,h-2)
    if mask in (3,7,11):
        return Navigation(title,listing),mask
    if mask!=15 or bottom-top<152:
        return None,mask
    return Geometry(Box(left+2,top+2,right-1,bottom-1),title,listing),mask


def outgoing_failure(tile):
    """Return geometry relative to the chat. Never retain the input frame."""
    diag = dict(bubble=None, band=None, icon=None, area=0, core=0)
    if not tile.size:
        return diag
    b, g, r = tile.astype(np.int16).transpose(2, 0, 1)
    # Pale blue or turquoise background, with holes for text. No maximum
    # height or top margin: a wrapped outgoing list can fill the viewport.
    tint = (g >= 185) & (g-r >= 13) & (b >= 145) & ((b-r >= 30) | (g-r >= 45))
    stats = cv2.connectedComponentsWithStats(tint.astype(np.uint8))[2]
    width = tile.shape[1]
    # A tinted avatar may hang below its message. A bubble must extend
    # beyond the right avatar rail even when it contains just one word.
    bubbles = [(y+h, x, y, x+w) for x, y, w, h, area in stats[1:].tolist()
               if 56 <= x <= width-56 and 5 <= width-x-w <= 88 and w >= 28 and h >= 18
               and area >= .45*w*h]
    if not bubbles:
        return diag
    bottom, left, top, right = max(bubbles)
    diag["bubble"] = (left, top, right, bottom)
    # Leave the incoming avatar rail and the bubble edge out of the mask.
    lo, hi = max(56, left-48), left-4
    if hi-lo < 10:
        return diag
    diag["band"] = (lo, top, hi, bottom)
    strip = tile[top:bottom, lo:hi].astype(np.int16)
    b, g, r = strip.transpose(2, 0, 1)
    red = ((r >= 190) & (r-g >= 70) & (r-b >= 70)).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(red)
    for i, (x, y, w, h, area) in enumerate(stats[1:].tolist(), 1):
        if not (10 <= w <= 32 and 10 <= h <= 32 and .8 <= w/h <= 1.25
                and 55 <= area <= 800 and .52 <= area/(w*h) <= .85):
            continue
        blob = (labels[y:y+h, x:x+w] == i).astype(np.uint8)
        contour = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0][0]
        perimeter = cv2.arcLength(contour, True)
        if 4*np.pi*cv2.contourArea(contour) < .72*perimeter**2:
            continue
        # Only count white pixels enclosed by the disk, never its white corners.
        inside = np.zeros_like(blob)
        cv2.drawContours(inside, [contour], -1, 1, -1)
        white = (strip[y:y+h, x:x+w].min(2) >= 208) & (inside != 0)
        yy, xx = np.where(white)
        diag.update(area=area, core=len(xx))
        if not (4 <= len(xx) <= .20*w*h and np.ptp(xx) <= .36*w
                and np.ptp(yy) >= .32*h and abs(xx.mean()-(w-1)/2) <= .16*w):
            continue
        surround = strip[max(0,y-2):y+h+2, max(0,x-2):x+w+2]
        background = (surround.min(2) >= 205) & (np.ptp(surround, axis=2) <= 28)
        background[min(2,y):min(2,y)+h, min(2,x):min(2,x)+w] = False
        if background.sum() < .75*(background.size-w*h):
            continue
        diag["icon"] = (lo+x, top+y, w, h)
        break
    return diag


def selector(px,listing,ocr,active,registry,templates):
    """Only locate another visible matching test label. Never search through previews."""
    tile=listing.crop(px)
    blue,green,red=tile.astype(np.int16).transpose(2,0,1)
    highlight=(blue-red>80)&(blue-green>30)&(blue>210)
    rows=np.flatnonzero(highlight[:,40:-10].mean(axis=1)>.47)
    if not 48<=len(rows)<=84 or rows[-1]-rows[0]>84:
        return 0,0,0,0,0,0
    top=int(rows[0])
    pitch=int(rows[-1]-top+1)
    # Locate the first line of bright text to the right of the avatar.
    band=red[top+7:top+pitch//2,60:min(166,red.shape[1]-3)]
    ink=(band>=152)
    ys=np.flatnonzero(ink.sum(axis=1)>=4)
    xs=np.flatnonzero(ink.sum(axis=0)>=2)
    if not len(ys) or not len(xs):
        return 0,0,0,0,0,0
    x=60+int(xs[0])
    y=top+7+int(ys[0])
    unit=max(11,min(19,round((pitch-37)/2)))
    ht=int(ys[-1]-ys[0]+1)
    if not (8<=ht<=23 and 60<=x<=105):
        return 0,0,0,0,0,0
    # Templates are confined to this session. For a new name family the operator
    # can open a registered group once to supply the selected-row appearance.
    count=min(5,len(registry.names[active-1]))
    width=count*unit
    ref=red[y:y+ht,x:x+width].astype(np.float32)
    if ref.std()<27 or x+width+4>tile.shape[1]:return 0,0,0,unit,0,0
    templates[(active,unit)]=ref
    points=[]
    for (g,font),template in templates.items():
        if font!=unit or g not in registry.enabled:continue
        scan=(255-red[:,x-5:x+template.shape[1]+5]).astype(np.float32)
        hits=cv2.matchTemplate(scan,template,cv2.TM_CCOEFF_NORMED)
        for i in np.flatnonzero(hits.max(axis=1)>.64):
            yy=int(i)
            if top-6<=yy<=top+pitch+4 or yy<7 or yy+ht+6>=tile.shape[0]:continue
            if any(abs(yy-old[0])<ht for old in points):continue
            points.append((yy,x-5+int(hits[yy].argmax())))
    if not points or len(points)>18:return 0,0,0,unit,0,0
    band=Box(listing.left,listing.top,min(listing.right+48,listing.left+266),listing.bottom)
    badges=w.unread_badges(px,band,1.,w.LIMITS.badge_red_delta)
    found=[]
    locations={}
    dots=[]
    for yy,xx in points:
        x0,y0=xx+listing.left,yy+listing.top
        # Only the first line of a matched row, never its message preview.
        edge=listing.right-3
        line=px[y0-2:y0+ht+3,x0:edge]
        cols=np.flatnonzero((line.min(axis=2)<168).any(axis=0))
        if not len(cols) or cols[-1]>=line.shape[1]-3:continue
        end=min(edge,x0+max(unit*8+13,int(cols[-1])+6))
        label=Box(x0-4,y0-4,end,y0+ht+5)
        words=ocr.read(px,label,single_line=True)
        if len(words)!=1 or words[0].score<.90:continue
        name=words[0].text.strip()
        if name.endswith("外部"):
            tag=px[y0:y0+ht,x0+unit*min(6,len(name)-2):end]
            if not tag.size or (np.ptp(tag,axis=2)>45).mean()<.05:continue
            name=name[:-2].strip()
        target=registry.find(name,words[0].score)
        if not target:continue
        if target==active:return 0,0,0,unit,0,0
        cy=y0+ht//2
        found.append((target,cy))
        locations[cy]=x0+min(2*unit,max(2,int(cols[-1])-3))
        if any(not dot.edge and abs(dot.box.center[0]-(x0-unit-4))<=9
               and y0-15<=dot.box.center[1]<=y0+7 for dot in badges):dots.append(target)
    target,cy=registry.target(active,found,dots)
    unique=[g for g in registry.enabled if sum(t==g for t,_ in found)==1]
    unread=registry.priority or next((g for g in dots if g in unique),0)
    return locations.get(cy,0),cy,unread,unit,target,len(unique)


class Adaptive(w.Reader):
    def __init__(self,ocr,registry=None):
        self.registry=registry or Registry()
        self.templates={}
        self.target_id=0
        self.recovery=Recovery()
        self.recovered=[]
        super().__init__(ocr)
        self.pending=None
        self.shape=None
        self.last_layout={}
        self.away=False
        self.x=self.y=self.font=0

    def reset(self):
        super().reset()
        self.recovery.clear()
        self.recovered=[]
        self.marks=[]

    def sample(self,frame):
        self.recovered=[]
        t=time.perf_counter()
        px=frame.pixels
        geo,mask=locate(px)
        diag=dict(width=frame.width,height=frame.height,dpi=frame.dpi,seams=mask)
        if geo is None:
            self.reset()
            self.pending=None
            return {"state":"layout","visible":diag}
        b=geo.chat
        diag.update(listEdge=b.left-2,rightEdge=b.right+1,header=b.top-2,composer=b.bottom+1)
        # External groups have an extra subtitle. Recheck their title immediately
        # without losing the pending switch confirmation on an unchanged window.
        key=(frame.width,frame.height,frame.dpi,geo.listing,geo.title,b.left,b.right,b.bottom)
        if self.pending!=key:
            self.reset()
            self.pending=key
            return {"state":"sizing","visible":diag}
        key=key+(b.top,)
        self.shape=key
        header=(geo.title,b.top,w.token(geo.title.crop(px)))
        if header!=self.title_key:
            self.reset()
            spans=self.ocr.read(px,geo.title)
            self.active=self.registry.find(spans[0].text,spans[0].score) if len(spans)==1 else 0
            self.title_key=header
        if not self.active:
            return {"state":"title","visible":diag}
        if frame.scan:
            if self.active!=frame.scan:
                self.recovery.clear()
                return {"state":"title","visible":diag}
            data=self.recovery.sample(px,geo,self.active,frame.returning,self.ocr)
            if data is None:
                self.recovery.clear()
                return {"state":"changed","visible":diag}
            scan,self.recovered=data
            diag.update(scan)
            return dict(state="back",group=self.active,visible=diag,delta=w.metrics([]),
                        ms=round((time.perf_counter()-t)*1000),local="",
                        titleBox=frame.physical(geo.title),chatBox=frame.physical(geo.chat))
        side=w.token(geo.listing.crop(px))
        if side!=self.list_key:
            self.x,self.y,self.dot,self.font,self.target_id,self.reachable=selector(
                px,geo.listing,self.ocr,self.active,self.registry,self.templates)
            self.list_key=side
        page=w.token(b.crop(px))
        kind,tail="idle",[]
        if page!=self.chat_key:
            self.items,self.away,self.skip,self.diag=w.read_chat(px,self.ocr,b)
            self.items=attach_senders(px,b,self.items,self.ocr)
            # Fingerprint the bubble interior in memory. Only salted tags are sealed.
            self.marks=[]
            for row in self.items:
                q=row.message.box
                tile=q.crop(px)
                interior=tile[4:-4,5:-5]
                fingerprint=w.token(interior).hex() if interior.size and interior.std()>9 else ""
                # A repeatable label strip helps when OCR moves one character.
                # Do not sample outside this chat, including at the top edge.
                label=""
                if q.top>=b.top+22 and row.message.direction=="INBOUND":
                    line=px[q.top-22:q.top-1,b.left+12:min(b.right-12,b.left+334)]
                    if np.count_nonzero(line.min(axis=2)<170)>=20:label=w.token(line).hex()
                self.marks.append((fingerprint,label))
            kind,tail=self.track.update(self.active,self.items,self.away)
            if self.active in self.last_layout and self.last_layout[self.active]!=key and not self.away:
                kind,tail="reframe",[]
            if not self.away:self.last_layout[self.active]=key
            self.chat_key=page
        x=round(self.x*frame.width/px.shape[1])
        y=round(self.y*frame.height/px.shape[0])
        diag.update(self.diag)
        canScan=not self.away and self.recovery.prepare(px,geo,self.active)
        if self.away:self.recovery.clear()
        diag.update(priority=int(bool(self.dot and self.dot==self.target_id)),reachable=self.reachable,nextGroup=self.target_id,font=self.font,eligible=int(bool(y)),away=int(self.away),
                    labelRead=sum(r.source=="label" for r in self.items),
                    senderUnknown=sum(r.source=="unknown" for r in self.items),
                    selfCount=sum(r.source=="self" for r in self.items),
                    wechatCount=sum(bool(r.suffix) for r in self.items))
        return dict(state=kind,group=self.active,badge=self.dot,ms=round((time.perf_counter()-t)*1000),
                    skipped=self.skip,visible=dict(w.metrics(self.items),**diag),delta=w.metrics(tail),
                    local=w.preview(self.items),target=0 if self.away else y,targetX=x,targetGroup=0 if self.away else self.target_id,
                    canScan=bool(canScan),chatBox=frame.physical(geo.chat),
                    titleBox=frame.physical(geo.title),listBox=frame.physical(geo.listing))
