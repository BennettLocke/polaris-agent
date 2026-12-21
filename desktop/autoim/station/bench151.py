"""Polaris 0.15.1. Fixed fixtures only. No window control, user chat or sends.

The OCR import installs the reader's network ban. Real draft probes therefore
run in a separate invocation with a fixed scenario index and no caller text.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
import unicodedata

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import advice as a
import rehearsal as r
import probes

VERSION = '0.15.1'
CATALOG = [
    ['SJ1111', '【星禾】半斤', '黄色'],
    ['SJ1110', '【星禾】半斤', '红色'],
    ['SJ1188', '【星禾】二三两', '红色'],
    ['SJ6020', '【茶山】一斤', '蓝色'],
]
CAT = r.Catalog(CATALOG)
AT = '@北极星 '
YELLOW = AT + '请问星禾半斤黄色还有现货吗？'
RED = AT + '那红色呢？'
ASKS = ('有现货吗？', '还有货吗？', '库存多少？', '有货吗？', '还有库存吗？')


def pick(data):
    if data is None:
        return None
    return [data['intent'], data['sku'], data.get('qty', 0), data.get('unit', '')]


def expected(sku, qty=0, unit='套'):
    return ['stock', sku, qty, unit if qty else '']


def rules():
    """300 labelled last turns. Setup turns and clock ticks are never scored as messages."""
    from test_advice import msg
    from integrated import content
    cases = []
    for i in range(20):
        sku, title, color = CATALOG[i % 4]
        label = title.replace('【', '').replace('】', '') + color
        n = (1, 2, 5, 8, 10, 18, 20, 25, 30, 40, 50, 60, 88, 99, 100, 200, 300, 500, 999, 1200)[i]
        unit = ('套', '件', '个', '箱', '盒', '包')[i % 6]
        ask = ASKS[i // 4]
        prev = [msg(YELLOW), msg(str(n) + '套')]
        def case(tag, row, code, want=None, before=(), tick=0):
            if isinstance(row, str):
                row = msg(row)
            rows = [*before, row]
            state = a.advance(None, list(before), 100, 5, ('店员',)) if before else None
            decision = a.advance(state, [row], 120, 5, ('店员',))
            if tick:
                decision = a.advance(decision, [], 120 + tick, 5, tick=True)
            got = decision['code']
            plan = pick(r.plan([content(x) for x in rows], CAT)) if got in (a.MENTION, a.DUE) else None
            cases.append(dict(id='T%03d' % (len(cases)+1), tag=tag,
                              text=row.message.text, prior=[x.message.text for x in before],
                              want=[code, want], got=[got, plan],
                              passed=got == code and want == plan))
        case('款号', AT+sku+ask, a.MENTION, expected(sku))
        case('名称', AT+label+ask, a.MENTION, expected(sku))
        case('数量单位', AT+sku+'有'+str(n)+unit+'吗？', a.MENTION, expected(sku,n,unit))
        case('补充数量', '改成'+str(n)+unit, a.MENTION, expected('SJ1111',n,unit), prev[:1])
        case('换色', RED, a.MENTION, expected('SJ1110',n), prev)
        case('换规格', AT+'那二三两的呢？', a.MENTION, expected('SJ1188',n), [*prev,msg(RED)])
        case('换人', msg(AT+'这款还有吗？', who='另一位'), a.MENTION, expected(''), prev)
        case('数量不明', AT+'大约'+str(n)+'套', a.MENTION, None, prev[:1])
        case('风险', AT+sku+('退款','价格','地址','交期','发货')[i//4]+'怎么处理？', a.MANUAL)
        case('其他提及', '@北极星辰 '+label+ask, a.QUIET)
        case('普通等待', label+ask, a.WAIT, tick=299)
        case('五分钟到期', sku+ask, a.DUE, expected(sku), tick=300)
        case('右侧接手', msg('已接手'+str(n)+'套', 'OUTBOUND'), a.ANSWERED, before=prev)
        case('本群员工', msg(label+ask, who='店员'), a.ANSWERED, before=prev)
        case('同文再问', AT+sku+ask, a.MENTION, expected(sku), [msg(AT+sku+ask)])
    return cases


def continuity():
    """Count deliveries against isolated production ledgers, including restarts."""
    from integrated import History, Registry
    from test_continuity import SIZE, rows
    checks = {}
    with tempfile.TemporaryDirectory() as path:
        reg = Registry(r.GROUPS, (1,2,3))
        h = History(Path(path), reg)
        base = ['早上好','收到','测试起点']
        for g in reg.enabled:
            h.accept(g, rows(*base), 'base', SIZE)
        for g in (1,3,2):
            screen = rows(*base, YELLOW, YELLOW)
            key = str(g)
            v = h.accept(g, screen, 'append', SIZE)
            checks[key+'同文两条'] = v['fresh']==2 and v['total'+key]==2
            checks[key+'重看'] = h.accept(g,screen,'same',SIZE)['fresh']==0
        h = History(Path(path), reg)
        for g in reg.enabled:
            v = h.accept(g,rows(*base,YELLOW,YELLOW),'base',SIZE)
            checks[str(g)+'重启'] = v['fresh']==0 and v['total'+str(g)]==2
            v = h.accept(g,rows(*base[1:],YELLOW,YELLOW,RED),'shift',SIZE)
            checks[str(g)+'滚动'] = v['fresh']==1 and v['total'+str(g)]==3
        checks['分群'] = all(h.counters()['total'+str(g)]==3 for g in reg.enabled)
    return checks


def frame_cases(i):
    sku, title, color = CATALOG[i % 4]
    name = title.replace('【','').replace('】','') + color
    n = (i+1)*10
    ask = ASKS[(i//4)%5]
    # Each row is its own decision with a known previous state.
    return [
        (AT+('请问' if i<20 else '')+name+ask, a.MENTION, expected(sku)),
        (AT+sku+' 还有'+str(n)+'套吗？', a.MENTION, expected(sku,n)),
        (('请问' if i%2 else '')+sku+'\n'+ask, a.WAIT, None),
        (name+('价格','交期','发货','退款','地址')[i%5]+'怎么处理？', a.MANUAL, None),
        ('我已接手'+str(n)+'套', a.ANSWERED, None),
    ]


def paint(i):
    from PIL import Image, ImageDraw, ImageFont
    width = (620,740,810,680)[(i//2)%4]
    size = (14,15,16,17,15)[i%5]
    face = str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc')
    font, small = (ImageFont.truetype(face,n) for n in (size,12))
    frame = Image.new('RGB',(width,530),'#f5f7fa')
    draw = ImageDraw.Draw(frame)
    places = []
    sender = ('测试顾客','样品客户','测试组员','咨询客户')[i%4]
    for j,(text,code,_) in enumerate(frame_cases(i)):
        y = 52+96*j+(i%7)
        places.append(y)
        lines = text.splitlines()
        at = text.startswith(AT)
        width_px = 24 + int(max(font.getlength(t) for t in lines)) + (12 if at else 0)
        outbound = code == a.ANSWERED
        x = width-16-width_px if outbound else 16
        if not outbound:
            draw.text((x,y-23),sender,font=small,anchor='lt',fill='#556475')
        draw.rounded_rectangle((x,y,x+width_px,y+size+19+22*(len(lines)-1)),6,
                               fill='#c8e2ff' if outbound else '#e4e7eb')
        if at:
            right = x+18+int(font.getlength(AT.rstrip()))
            if (i+j)%2:
                draw.rounded_rectangle((x+10,y+6,right,y+size+12),3,fill='#c3d5e7')
            draw.text((x+14,y+10),AT.rstrip(),font=font,anchor='lt',fill='black')
            draw.text((right+6,y+10),text[len(AT):],font=font,anchor='lt',fill='black')
        else:
            for line,t in enumerate(lines):
                draw.text((x+10,y+10+line*22),t,font=font,anchor='lt',fill='black')
    return frame, places, sender, size


def norm(text):
    return ''.join(unicodedata.normalize('NFKC',text or '').split())


def distance(one,two):
    last = list(range(len(two)+1))
    for j,c in enumerate(one,1):
        row = [j]
        for k,d in enumerate(two,1):
            row.append(min(row[-1]+1,last[k]+1,last[k-1]+(c!=d)))
        last = row
    return last[-1]


def vision(batch):
    import numpy as np
    from integrated import w,content
    from senders import attach_senders
    reader = w.LocalTextRecognizer()
    rows = []
    for i in range(batch*5,batch*5+5):
        image, places, sender, size = paint(i)
        region = w.Box(0,0,image.width,image.height)
        px = np.asarray(image)[:,:,::-1].copy()
        items,away,_,_ = w.read_chat(px,reader,region)
        found = list(attach_senders(px,region,items,reader))
        for j,(text,code,want) in enumerate(frame_cases(i)):
            # Never match by the answer text or silently zip away missed bubbles.
            hits = [x for x in found if abs(x.message.box.top-places[j])<26]
            found = [x for x in found if abs(x.message.box.top-places[j])>=26]
            row = hits[0] if len(hits)==1 else None
            received = row.message.text if row else ''
            got = a.advance(None,[row],100,5)['code'] if row else -1
            plan = pick(r.plan([content(row)],CAT)) if got in (a.MENTION,a.DUE) else None
            side = 'OUTBOUND' if code==a.ANSWERED else 'INBOUND'
            direction = bool(row and row.message.direction==side)
            name = bool(row and norm(row.message.sender_name)==sender) if side=='INBOUND' else None
            result = dict(id='V%03d'%(i*5+j+1), tag=('提及','数量','多行','风险','接手')[j],
                          font=size,text=text,received=received,detected=bool(row),
                          method=row.message.method if row else '',status=getattr(row.message,'status','') if row else '',
                          chars=len(norm(text)),errors=distance(norm(text),norm(received)),
                          exact=norm(text)==norm(received),sender=name,direction=direction,
                          extras=max(0,len(hits)-1),want=[code,want],got=[got,plan],
                          passed=bool(not away and direction and got==code and plan==want))
            rows.append(result)
        rows[-1]['extras'] += len(found)
    return rows


def health():
    data = probes.read(ROOT)
    # No cards, drafts, chat or names are needed by the overnight collector.
    events = data.pop('events')
    data['groups'] = {}
    for e in events:
        data['groups'][str(e['g'])] = {k:e[k] for k in ('t','total','holes','judge','pState')}
    return data


def samples():
    return [
        ([YELLOW],expected('SJ1111')),
        ([YELLOW,'300套'],expected('SJ1111',300)),
        ([YELLOW,RED],expected('SJ1110')),
        ([YELLOW,'300套',RED,'那二三两的呢？'],expected('SJ1188',300)),
        (['请问SJ1111有1套吗？'],expected('SJ1111',1)),
        ([AT+'SJ1111还有20箱吗？'],expected('SJ1111',20,'箱')),
        ([AT+'SJ1110还有现货吗？'],expected('SJ1110')),
        (['请问星禾半斤黄色还有现货吗？'],expected('SJ1111')),
    ]


def consistent(stock,text):
    patterns = {'zero':'没有可用库存','available':'目前有可用库存','unknown':'核实|核对|确认|查询',
                'enough':'能满足','short':'库存不足','unit':'计量单位'}
    if not re.fullmatch(r'[\u3400-\u9fff，。！？、～]{6,86}', text):
        return False
    if re.search('保证|承诺|发货|已经预留|锁定|一定|上一款|上一种|上一颜色',text):
        return False
    if stock not in patterns or not re.search(patterns[stock],text):
        return False
    claims = ('没有可用库存','目前有可用库存','能满足','库存不足','计量单位')
    return not any(t in text and t!=patterns[stock] for t in claims)


def probe(index):
    # One fresh request at most. This path never imports the desktop reader.
    state = health()
    if not (state['live'] and state['trial'] and state['worker'] and not state['alerts']):
        return dict(skipped='observer',passed=False)
    from https_preview import Gateway
    from preview_link import execute
    class Link:
        def __init__(self):
            self.gateway = Gateway()
        def catalog(self):
            return execute(self.gateway,dict(op='catalog'))
        def draft(self, **kwargs):
            if pick(kwargs)!=want:
                raise ValueError('unverified plan')
            return execute(self.gateway,dict(op='draft',args=kwargs))
    messages,want = samples()[index]
    rows = [dict(name='样例',kind='TEXT',direction='INBOUND',text=t) for t in messages]
    entry = dict(key=secrets.token_hex(16),start=time.monotonic())
    r.Session(Link()).work(entry,rows,'mention' if messages[0].startswith(AT) else 'timeout')
    stats = entry['result'][1]
    if not stats.get('pReady'):
        return dict(case=index,passed=False,error='preview',want=want)
    card = entry['card']
    stock = r.STOCKS[stats['pStock']-1]
    source = ('mimo','guard','fallback')[stats['pSource']-1]
    ok = (card['sku']==want[1] and stats['pProduct'] and consistent(stock,card['draft'])
          and stock in (('zero','unknown','short','enough','unit') if want[2] else ('zero','unknown','available')))
    return dict(case=index,passed=bool(ok),sku=card['sku'],stock=stock,source=source,
                draft=card['draft'],ms=stats['pWait'],want=want)


def run(args):
    if args==['health']:
        return health()
    if args==['rules']:
        return dict(rows=rules(),checks=continuity())
    if len(args)==2 and args[1] in tuple('01234567'):
        if args[0]=='ocr':
            return dict(rows=vision(int(args[1])))
        if args[0]=='sample':
            return probe(int(args[1]))
    raise ValueError('unsupported action')


if __name__=='__main__':
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        result = run(sys.argv[1:])
    print(json.dumps(dict(result, version=VERSION),ensure_ascii=True,separators=(',',':')))
