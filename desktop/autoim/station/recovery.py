"""Bounded, in-memory registration of *one* verified WeCom chat. No GUI calls."""
import numpy as np
import cv2
import watch as w
from autoim.wecom.visual_history import same_history_viewport


def same(a,b):
    if a.shape!=b.shape:return False
    # Ignore only the scroll bar lane. Include all message pixels.
    delta=cv2.absdiff(a[:,:-12],b[:,:-12])
    return np.count_nonzero(delta>15)<max(24,delta.size*.0002)


def shift(prev,older):
    """Unique positive downward motion in the shared part of both viewports."""
    if prev.shape!=older.shape:return None
    if same(prev,older):return 0
    h,width=prev.shape[:2]
    if h<140 or width<180:return None
    def features(a):
        gray=cv2.cvtColor(a[:,:-12],cv2.COLOR_BGR2GRAY)
        return cv2.resize(cv2.absdiff(gray[1:],gray[:-1]),(144,h-1),interpolation=cv2.INTER_AREA)
    a,b=features(prev),features(older)
    n=max(84,min(h//3,260))
    ref=a[:n]
    if np.count_nonzero(ref>8)<60:return None
    values=cv2.matchTemplate(b,ref,cv2.TM_CCORR_NORMED).ravel()
    d=int(values.argmax())
    if d<7 or values[d]<.88:return None
    # Repeated line layouts are common. Resolve ties on the full overlap,
    # preserving the numbers and punctuation that distinguish similar lines.
    candidates=np.flatnonzero(values>=values[d]-.026)
    if len(candidates)>18:return None
    valid=[int(i) for i in candidates if i>=1 and same(prev[:-i],older[i:])]
    return valid[0] if len(valid)==1 and valid[0]>=7 else None


class Book:
    def __init__(self,first,region=None):
        self.base=self.last=self.pixels=first.copy()
        self.region=region
        self.steps=0
        self.offset=0

    def compatible(self,region):
        return same_history_viewport(self.region,region)

    def home(self,page):
        return same(self.base,page)

    def arrived(self,page,at_bottom):
        # A new tail can shift the original page upwards before we get back.
        if not at_bottom:return False
        moved=shift(page,self.base)
        return bool(moved and moved*3<=len(page))

    def add(self,page):
        if self.steps>=12:return None
        n=shift(self.last,page)
        if not n:return n
        if (len(self.pixels)+n)*page.shape[1]>7200000:return None
        self.pixels=np.concatenate([page[:n],self.pixels],axis=0)
        self.last=page.copy()
        self.offset+=n
        self.steps+=1
        return n

    def older(self,reader):
        if not self.offset:return []
        h,width=self.pixels.shape[:2]
        region=w.Box(0,0,width,h)
        rows,_,_,_=w.read_chat(self.pixels,reader,region)
        from senders import attach_senders
        older=[row for row in rows if row.message.box.top<self.offset+3]
        return attach_senders(self.pixels,region,older,reader)


class Recovery:
    def __init__(self):
        self.clear()
        self.done={}

    def clear(self):
        self.book=None
        self.group=0
        self.key=None
        self.stop=False

    def prepare(self,px,geo,g):
        page=geo.chat.crop(px)
        signature=(geo.chat,w.token(page[:,:-12]))
        if self.done.get(g)==signature:
            self.clear()
            return False
        if self.key!=signature or self.group!=g:
            self.book=Book(page,geo.chat)
            self.group=g
            self.key=signature
            self.stop=False
        return True

    def sample(self,px,geo,g,returning,reader):
        if self.group!=g or not self.book or not self.book.compatible(geo.chat):return None
        self.done[g]=self.key
        page=geo.chat.crop(px)
        home=self.book.home(page)
        advanced=False
        if returning and not home:
            bar=w.detect_scroll_thumb(px,geo.chat,1.)
            advanced=self.book.arrived(page,bar and 0<=geo.chat.bottom-bar.bottom<=12)
            home=advanced
        if returning:
            move=0
        elif not self.stop:
            move=self.book.add(page)
            self.stop=not move
        else:
            move=None
        # Only one copy of a recovered message, after return has been verified.
        report=dict(backHome=int(home),backAdvanced=int(advanced),backStep=self.book.steps,backPixels=self.book.offset,
                    backMove=move or 0,backUncertain=int(move is None))
        rows=[]
        if home and returning:
            rows=self.book.older(reader)
            self.clear()
        return report,rows
