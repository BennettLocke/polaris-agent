"""Fixed local test route. Input is an operation, a step and a WXWork frame.
No arbitrary names or outgoing strings are accepted. No screenshots are stored.
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import adaptive
import watch as w
import numpy as np
import cv2
from groups import Registry

NAMES = ('北极星测试群', '北极星测试群2', '北极星测试群3')
ROUTE = (2, 3, 1, 2, 3, 1)
MARKERS = tuple('北极星发送测试%02d' % i for i in range(2, 8))
if globals().get('LAB16',False):
    ROUTE = ROUTE*6
    MARKERS = tuple('北极星发送测试%02d' % i for i in range(8,38))+('北极星草稿测试88',)*6
Box = w.Box


class ExactTarget(Registry):
    def __init__(self, target):
        super().__init__(NAMES, (1, 2, 3))
        self.want = target

    def target(self, active, found, dots=()):
        hits = [p for p in found if p[0] == self.want]
        return hits[0] if len(hits) == 1 else (0, 0)


def single(reader, px, box, expected, minimum=.93):
    words = reader.read(px, box)
    return len(words) == 1 and words[0].score >= minimum and words[0].text.strip() == expected


def fixed_line(reader, px, entry, marker, xx, yy):
    """Accept only an exact line. A blinking caret is taller than the type."""
    if single(reader, px, entry, marker, .95):
        return True
    if not globals().get('LAB16', False) or marker not in MARKERS:
        return False
    ink = entry.crop(px).min(2) < 235
    end = int(xx.max())
    tall = np.flatnonzero(ink.sum(axis=0) >= 19)
    if len(tall) == 1 and tall[0] == end and end >= 113:
        ink[:, end] = False
    rows, cols = np.nonzero(ink)
    if not len(rows) or not 106 <= np.ptp(cols) <= 145 or np.ptp(rows) > 21:
        return False
    # Crop the whole ink span, never a prefix or a guessed number of digits.
    line = Box(entry.left + max(0,int(cols.min())-4), entry.top + max(0,int(rows.min())-5),
               entry.left + int(cols.max())+1, entry.top + int(rows.max())+6)
    words = reader.read(px,line,single_line=True)
    return len(words)==1 and words[0].score >= .96 and words[0].text.strip()==marker


def composer(px, geo, reader, marker, *, notice_draft=False):
    height = len(px)
    left, right, top = geo.chat.left-2, geo.chat.right+1, geo.chat.bottom+1
    if height-top < 133 or right-left < 390:
        return 'size', None, None
    entry = Box(left+21, top+35, right-21, height-49)
    body = entry.crop(px)
    if not body.size:
        return 'composer', None, None
    white=np.mean(body.min(2)>248)
    if white<.94:
        # Dense multiline drafts must still pass exact_lines and button guards.
        # Never relax the empty-editor requirement before taking a job.
        if notice_draft and white>=.82:return 'draft',entry,None
        return 'composer', entry, None
    yy, xx = np.nonzero(body.min(2) < 235)
    if not len(xx) or (max(xx) < 21 and max(xx)-min(xx) <= 2 and max(yy) < 37):
        return 'empty', entry, None
    if max(yy) > 42 or max(xx) > 215 or min(xx) > 22 or not fixed_line(reader, px, entry, marker, xx, yy):
        return 'draft', entry, None
    action = Box(right-113, height-57, right-17, height-17)
    words = reader.read(px, action)
    if len(words) != 1 or words[0].score < .83 or w.clean(words[0].text) not in ('发送(S)', '发送'):
        return 'button', entry, None
    return 'ready', entry, words[0].box


def outgoing(px, geo, reader, marker):
    """Look only for the lowest right-side blue bubble, reject adjacent failure icons."""
    right = geo.chat.right
    strip = Box(right-288, geo.chat.top, right, geo.chat.bottom)
    band = strip.crop(px)
    b, g, r = band.astype(np.int16).transpose(2, 0, 1)
    blue = (b >= 243) & (b-r >= 32) & (g >= 206) & (g-r >= 13)
    components = cv2.connectedComponentsWithStats(blue.astype(np.uint8))[2][1:]
    bubbles = [(int(y+h), int(x), int(y), int(x+width)) for x, y, width, h, area in components
               if area >= 640 and width >= 35 and h >= 20 and 9 <= strip.width-x-width <= 24]
    if not bubbles:
        return 'no_bubble', None
    end, x, y, edge = max(bubbles)
    if not 104 <= edge-x <= 225 or not 25 <= end-y <= 54:
        return 'other_bubble', None
    icon = band[y:end, max(0, x-51):x].astype(np.int16)
    if ((icon[:, :, 2]-icon[:, :, 0] > 55) & (icon[:, :, 2] > 188)).sum() >= 6:
        return 'failed', None
    box = Box(strip.left+x, strip.top+y, strip.left+edge, strip.top+end)
    if not single(reader, px, box, marker, .93):
        return 'other_bubble', None
    return 'bubble', Box(box.left-43, box.top, box.right, box.bottom)


def popup_group(px, reader, cy, names=NAMES):
    """Split on the gap between a complete group name and its member count.
    The final digit in a group name stays with the name even if highlighted
    differently. Do not infer it from the search term or from row order.
    """
    row = px[cy-11:cy+14,135:361]
    cols = np.flatnonzero((row.min(2)<185).any(axis=0))+135
    if not len(cols):
        return None
    parts = np.split(cols, np.flatnonzero(np.diff(cols)>6)+1)
    if len(parts) not in (2,3):
        return None
    start, end = int(parts[0][0]), int(parts[0][-1])
    if not 140<=start<=145 or not 80<=end-start<=103:
        return None
    def isolated(part):
        a,b = int(part[0]), int(part[-1])
        words = reader.read(px,Box(a-4,cy-13,b+5,cy+15),single_line=True)
        if len(words)!=1:
            return '',0.
        return words[0].text.strip(), words[0].score
    name, score = isolated(parts[0])
    if name not in names or score<.93:
        return None
    if not (80<=end-start<=85 if name==NAMES[0] else (94<=end-start<=103 if name=="北极星通知中心" else 87<=end-start<=95)):
        return None
    metadata = [isolated(part) for part in parts[1:]]
    tags = [w.clean(txt) for txt,prob in metadata if prob>=.84]
    if len(tags)!=len(metadata):
        return None
    if '外部' in tags:
        tags.remove('外部')
    if len(tags)!=1 or not re.fullmatch(r'\(\d{1,5}\)',tags[0]):
        return None
    return name


def search_result(px, reader, target, names=NAMES, selection=None):
    """The B client opens a 400px popup, not a filtered version of the sidebar."""
    # Coordinates relative to the main client, normalized to 96 dpi. The first
    # rows use a 64px pitch. Other sections and the global search are off limits.
    header = Box(80, 63, 147, 89)
    if not single(reader, px, header, '群聊', .90):
        return 'no_section', None
    hits = []
    def selected():
        selection["matches"]=len(hits)
        return "result",hits[0]
    for row in range(5):
        cy = 121+row*64
        isolated = popup_group(px, reader, cy, names)
        if isolated:
            if isolated == target:
                hits.append(Box(142,cy-10,219,cy+11))
            continue
        line = Box(135, cy-24, 361, cy+27)
        labels = reader.read(px, line)
        if any('进入全局搜索' in el.text and el.score >= .80 for el in labels):
            if not row:
                return 'no_match', None
            break
        # The footer is 13px lower than a normal result, sometimes split into
        # separate words. Check it explicitly instead of scanning underlying chats.
        if not labels or not any('北极星' in item.text for item in labels):
            footer = reader.read(px, Box(132, cy-10, 365, cy+32))
            if row and any('进入全局搜索' in w.clean(el.text) and el.score >= .80 for el in footer):
                break
            return selected() if selection is not None and hits else ('structure', None)
        group = ''.join(item.text.strip() for item in sorted(labels,key=lambda z:z.box.left))
        suffix = re.fullmatch(r'(北极星测试群[23]?|北极星通知中心)\s*(?:外部\s*)?[(（]\s*\d{1,5}\s*[)）](?:\s*外部)?',group)
        if not suffix or suffix.group(1) not in names or min(el.score for el in labels)<.88:
            return selected() if selection is not None and hits else ('name_count', None)
        if any(abs(item.box.center[1]-cy)>9 for item in labels):
            return selected() if selection is not None and hits else ('structure', None)
        name = suffix.group(1)
        if name == target:
            hits.append(Box(142,cy-10,219,cy+11))
    else:
        return selected() if selection is not None and hits else ('incomplete', None)
    if selection is not None and hits:
        return selected()
    if len(hits)!=1:
        return ('multiple' if hits else 'no_match'), None
    return 'result', hits[0]


def search_box(px,geo):
    # listing.right excludes the divider and its 3 px gutter. The add icon
    # is 32 px left of the divider, the clear button a further 40 px left.
    seam=geo.title.left-7
    estimate=seam-72
    if abs(geo.listing.right+3-seam)>2 or estimate<202:return None
    candidates=[]
    for delta in (0,-1,1,-2,2,-3,3,-4,4,-5,5):
        right=estimate+delta+21
        query=Box(108,22,right,54)
        if search_bar(px,query):
            plus=px[26:50,right+7:right+31].min(2)<181
            rank=int(plus[4:20,12].sum())+int(plus[12,4:20].sum())
            candidates.append((rank,-abs(delta),right))
    return Box(108,22,max(candidates)[2] if candidates else estimate+21,54)


def focused_search(px,query):
    # Blue focus border and a white editor are independent of the query glyphs.
    border=px[21:25,92:query.right-20]
    area=px[26:50,82:query.right-6]
    if not border.size or not area.size:return False
    return bool((area.min(2)>236).mean()>.58 and
                ((border[:,:,0]>187)&(border[:,:,2]<135)).mean(1).max()>.74)


def search_bar(px,query):
    # Dedicated 96 DPI desktop. Locate the X by the native add button
    # even when an interrupted query was truncated or occluded by a caret.
    right=query.right
    if query.left!=108 or right<223 or right+36>=px.shape[1]:return False
    strip=px[26:50,82:right-6].min(2)
    plus=px[26:50,right+7:right+31].min(2)
    return bool((strip>=205).mean()>.58 and (plus>=205).mean()>.72
                and (plus[10:15,4:20]<181).sum()>=8 and (plus[4:20,10:15]<181).sum()>=8)


def recover_search(px,reader,query,owned=""):
    # A notification or change of conversation can interrupt S -> F -> Q.
    # A focused blank field has only a thin caret. The dedicated station can clear a native search X.
    field=Box(query.left,26,query.right-31,49)
    a=field.crop(px)
    if a.size==0 or float((a.min(2)>=215).mean())<.62:
        return ""
    ink=a.min(2)<207
    vertical=np.flatnonzero(ink.sum(0)>=18)
    if len(vertical)==1:
        ink[:,vertical[0]]=False
    if ink.any():
        y0,x0=np.nonzero(ink)
        if len(x0)<=48 and np.ptp(x0)<=1 and np.ptp(y0)>=12 and max(x0)<17:
            return "blank"
    if not ink.any():
        return "blank"
    # A residual fixed route must also show the native clear button.
    icon=Box(query.right-31,29,query.right-11,47).crop(px)
    y,x=np.nonzero(icon.min(2)<185)
    if not 8<=len(x)<=75 or not 5<=np.ptp(x)<=13 or not 5<=np.ptp(y)<=13:
        return ""
    cross=(np.minimum(abs(x-10-(y-9)),abs(x-10+(y-9)))<=2).mean()
    if cross<.78 or abs(x.mean()-10)>3 or abs(y.mean()-9)>3:return ""
    # A probe can leave a clipped name. The physical cross on the dedicated
    # station is sufficient without reconstructing the clipped query text.
    if cross>.9 and len(x)>=12 and abs(x.mean()-10)<2 and abs(y.mean()-9)<2 and np.ptp(x)>=6 and np.ptp(y)>=6:
        return "fixed"
    names=NAMES+("北极星通知中心",)+((owned,) if owned else ())
    words=reader.read(px,field,single_line=True)
    if len(words)==1 and words[0].score>=.95 and words[0].text.strip() in names:
        return "fixed"
    return ""


def inspect(frame, reader, op, step, session=None, popup=None, navigation=None):
    if not 0 <= step < len(ROUTE) or not op or len(op)!=1 or op not in ('LSFQEDVK' if globals().get('LAB16') else 'LSFQEDV'):
        return dict(state='route')
    if (op == 'L' and step%6 >= 3) or (op in ('S','F','Q','K') and step%6 < 3):
        return dict(state='route')
    px = frame.pixels
    # An independent owned popup can conceal the page dividers. Reuse only
    # the immediately preceding focus geometry, never its title or draft text.
    anchor = session.pop('focus', None) if session is not None else None
    bootstrap = bool(navigation and navigation[0]==0 and op in ("S","F","Q") and step==3)
    key = (step, frame.width, frame.height, frame.dpi, bootstrap)
    if op == 'Q':
        if (not anchor or anchor[0] != key or frame.dpi != 96 or popup is None
                or (popup.width, popup.height, popup.dpi) != (390, 405, 96)):
            return dict(state='anchor')
        geo = anchor[1]
    elif bootstrap:
        geo,mask=adaptive.locate_navigation(px)
        if not geo or frame.dpi!=96:
            return dict(state='layout')
    else:
        geo, mask = adaptive.locate(px)
        if geo is None or mask != 15:
            return dict(state='layout')
    target = ROUTE[step]
    previous = ROUTE[step-1]
    names = NAMES
    if navigation is not None:
        if op not in ("S","F","Q") or step!=3:
            return dict(state="scope")
        if len(navigation)==4:
            previous,target,table,query_text=navigation
            if (not bootstrap and previous not in table) or target not in table or target==previous:return dict(state="scope")
            names={k-1:v for k,v in table.items()}
        else:
            previous,target = navigation
            names = NAMES+("北极星通知中心",)
            if (not bootstrap and previous not in (1,2,3,4)) or target not in (1,2,3,4) or target==previous:
                return dict(state="scope")
    active = previous if op in ('L','S','F','Q','K') else target
    if bootstrap:
        payload = dict(title=frame.physical(geo.title),group=0)
    else:
        if not single(reader, px, geo.title, names[active-1]):
            return dict(state='title')
        marker = MARKERS[step]
        state, entry, button = composer(px, geo, reader, marker)
        if state != ('ready' if op == 'D' else 'empty'):
            return dict(state='not_empty' if state == 'ready' else state)
        payload = dict(title=frame.physical(geo.title), entry=frame.physical(entry), group=active)
    def point(kind, box, pos=None):
        x, y = pos if pos else box.center
        return dict(payload, state=kind, guard=frame.physical(box),
                    x=round(int(x)*frame.width/px.shape[1]), y=round(int(y)*frame.height/px.shape[0]))
    if op == 'L':
        x, y, _, _, selected, _ = adaptive.selector(px, geo.listing, reader, active, ExactTarget(target), {})
        if selected != target or not x or not y:
            return dict(state='list')
        return point('label', Box(geo.listing.left+62, y-11, geo.listing.right, y+11), (x, y))
    if op in ('S','F','Q','K'):
        # At 96 logical DPI the main search field ends just before the plus button.
        query = search_box(px,geo) if navigation and op in ("S","F") else Box(108,22,geo.listing.right-52,54)
        if query is None or query.width < 115:
            return dict(state='narrow')
        if op == 'S':
            if not single(reader, px, query, '搜索', .85):
                if bootstrap and not (search_bar(px,query) or focused_search(px,query)):
                    return dict(state="search")
                recovery=recover_search(px,reader,query,(session or {}).get("owned","")) if navigation else ""
                if recovery=="fixed" or (navigation and recovery!="blank" and (search_bar(px,query) or focused_search(px,query))):
                    return point("clear_fixed",query,(query.right-21,38))
                if recovery!="blank":
                    return dict(state='search')
            return point('search_box', query, (134, 38))
        if op == 'F':
            field = Box(82, 26, geo.listing.right-60, 49).crop(px)
            if np.mean(field.min(2) >= 249) < .65:
                return dict(state='no_focus')
            labels = reader.read(px, query)
            if navigation and recover_search(px,reader,query)!="blank" and not (len(labels)==1 and labels[0].text.strip()=="搜索"):
                return dict(state="query_busy")
            if labels and not (len(labels) == 1 and labels[0].text.strip() == '搜索'):
                return dict(state='query_busy')
            if session is not None:
                session['focus'] = (key, geo)
            return point('search_focus', query)
        field = Box(80, 20, geo.listing.right-15, 56)
        labels = reader.read(px, field)
        wanted=query_text if navigation and len(navigation)==4 else names[target-1]
        matches = [word for word in labels if word.score >= .91 and word.text.strip() == wanted]
        if len(matches)!=1 and navigation and len(navigation)==4 and target>4:
            # Recheck the whole editor, excluding icons and any isolated tall caret.
            area=Box(108,26,223,50)
            ink=area.crop(px).min(2)<178
            vertical=np.flatnonzero(ink.sum(axis=0)>=19)
            if len(vertical)==1 and vertical[0]>=18 and not ink[:,vertical[0]+1:].any():
                area=Box(area.left,area.top,area.left+int(vertical[0]),area.bottom)
            result=reader.read(px,area,single_line=True)
            if len(result)==1 and result[0].score>=.94 and result[0].text.strip()==wanted:
                matches=result
        if len(matches) != 1:
            # A blinking caret after the name may be recognized as a bar.
            # Require a real tall one-pixel caret and an exact second OCR read.
            core = Box(107,26,224,50)
            ink = core.crop(px).min(2)<178
            vertical = np.flatnonzero(ink.sum(axis=0)>=19)
            if (len(vertical)!=1 or vertical[0] < (18 if navigation and len(navigation)==4 and target>4 else 86) or ink[:,vertical[0]+1:].any()
                    or not any(word.text.strip()==wanted+'|' for word in labels)):
                return dict(state='query')
            text_box = Box(core.left,core.top,core.left+int(vertical[0]),core.bottom)
            result = reader.read(px,text_box,single_line=True)
            if len(result)!=1 or result[0].text.strip()!=wanted or result[0].score<.94:
                return dict(state='query')
        if op == 'K':
            # Restore the anchor only from a fresh exact group, empty composer,
            # unchanged dimensions and an exact query. Q must verify it again.
            if session is None:
                return dict(state='anchor')
            session['focus'] = (key,geo)
            return point('query_visible',query)
        selection={} if navigation is not None else None
        if navigation and len(navigation)==4 and target>4:
            from scanner25 import confirmed_result
            kind,box=confirmed_result(popup.pixels,reader,names[target-1],selection)
        else:
            known=tuple(names[i] for i in range(4)) if isinstance(names,dict) else names
            kind, box = search_result(popup.pixels, reader, names[target-1], known,selection)
        if selection is not None:
            payload.update(selection)
        if box is None:
            return dict(state=kind)
        right=388 if navigation and len(navigation)==4 and target>4 else 362
        return point(kind, Box(135, box.top-3, right, box.bottom+3), box.center)
    if op == 'V':
        kind, box = outgoing(px, geo, reader, marker)
        return point(kind, box) if box else dict(state=kind)
    # Detect a pre-existing matching outgoing marker before typing or submitting.
    existing, _ = outgoing(px, geo, reader, marker)
    if existing in ('bubble', 'failed'):
        return dict(state='existing' if existing == 'bubble' else existing)
    if op == 'D':
        return point('ready', button)
    return point('blank', entry, (entry.left+42, entry.top+23))


class DryReader:
    """Reuse only byte-identical crops at the same position in non-sending rehearsals."""
    def __init__(self, reader):
        self.reader = reader
        self.items = {}
        self.calls = 0

    def read(self, px, box, *, single_line=False):
        self.calls += 1
        if self.calls % 240 == 0 or len(self.items) >= 64:
            self.items.clear()
        crop = box.crop(px)
        if crop.nbytes > 390000:
            return self.reader.read(px,box,single_line=single_line)
        key = (box.left,box.top,box.right,box.bottom,crop.shape,single_line,crop.tobytes())
        if key not in self.items:
            self.items[key] = self.reader.read(px,box,single_line=single_line)
        return self.items[key]


def main():
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        reader = w.LocalTextRecognizer()
    session = {}
    dry_reader = DryReader(reader)
    pipe = sys.stdin.buffer
    while True:
        head = pipe.read(2)
        if not head:
            return
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                frame = adaptive.receive(pipe)
                op = chr(head[0])
                panel = adaptive.receive(pipe) if op == 'Q' else None
                preview = globals().get('LAB16') and 30 <= head[1] < 36
                result = inspect(frame, dry_reader if preview else reader, op, head[1], session, panel)
            except Exception:
                session.clear()
                result = dict(state='reader')
        print(json.dumps(result, separators=(',', ':')), flush=True)


if __name__ == '__main__' and not globals().get('LAB17'):
    main()
