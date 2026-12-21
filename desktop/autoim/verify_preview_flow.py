"""A-only sequence replay. Run with build/AutoIM/runtime/python.exe -I -B.
No connection, real desktop access, model quota or saved images required.
"""
import io,os,sys,time,tempfile,contextlib
from pathlib import Path

reader_dir=Path(__file__).resolve().parents[2]/'build'/'AutoIM'/'Reader15'
sys.path.insert(0,str(reader_dir))
from test_adaptive import encode,fake
from verify_preview import w,np,Image,ImageDraw,ImageFont
from integrated import History,adaptive
from rehearsal import Session

class Offline:
    def __init__(self):
        self.seen=[]
    def catalog(self):
        return [['SJ1111','【星禾】半斤','黄色'],['SJ1110','【星禾】半斤','红色']]
    def draft(self,**args):
        self.seen.append(args)
        stock='available' if args['sku']=='SJ1111' else 'zero'
        return dict(stock=stock,checked=int(time.time()),source='fallback',
                    product=args['sku'],draft='测试用模拟回复')

def frame(count,highlight=True,human=False):
    surface=Image.fromarray(fake(1280,1060)[:,:,::-1].copy())
    d=ImageDraw.Draw(surface)
    def label(x,y,text,size=15):
        font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'),size)
        d.text((x,y),text,font=font,anchor='lt',fill='black')
    # Two baseline bubbles plus a distinct third anchor.
    d.rounded_rectangle((326,270,480,305),6,fill='#e4e7eb')
    label(336,280,'历史文字')
    cases=[('请问星禾半斤黄色还有现货吗？',304),('那红色呢？',172),('SJ1111 还有现货吗？',240)]
    for n,(text,width) in enumerate(cases[:count]):
        y=370+100*n
        label(326,y-23,'测试顾客',12)
        d.rounded_rectangle((326,y,326+width,y+34),6,fill='#e4e7eb')
        if highlight and n==count-1:
            d.rounded_rectangle((336,y+6,405,y+27),3,fill='#c3d5e7')
        label(340,y+10,'@北极星')
        label(411,y+10,text)
    if human:
        d.rounded_rectangle((960,670,1102,705),6,fill='#c8e2ff')
        label(970,680,'我接手了')
    return adaptive.receive(io.BytesIO(encode(np.asarray(surface)[:,:,::-1].copy(),96)))

def run():
    with tempfile.TemporaryDirectory() as path:
        with contextlib.redirect_stderr(io.StringIO()):reader=w.LocalTextRecognizer()
        h=History(Path(path))
        agent=adaptive.Adaptive(reader,h.registry)
        gateway=Offline()
        preview=Session(gateway)
        for n in range(6):
            pixels=frame(min(n,3),highlight=n<4,human=n==5)
            for attempt in range(50):
                r=agent.sample(pixels)
                if r['state']=='sizing':continue
                assert r.get('group')==1 and not agent.away
                geo=[r['visible'][k] for k in ('width','height','dpi','listEdge','rightEdge','composer','header')]
                v=h.observe(1,agent.items,r['state'],geo,agent.marks,True)
                if v.get('checking'):continue
                _,stats=preview.step(h,1,v,r['state'])
                if stats['pState']!=1:break
                time.sleep(.02)
            print('frame',n,'rows',len(agent.items),'new total',v['total1'],'gaps',v['holes1'],
                  'preview',stats['pState'],'stock',stats.get('pStock',0),flush=True)
            assert not v['holes1'] and v['total1']==[0,1,2,3,3,4][n]
            assert stats.get('pStock',0)==[0,1,2,1,1,0][n]
            assert stats.get('pContext',0)==int(n==2)
        assert [(r['sku'],r['intent']) for r in gateway.seen]==[(k,'stock') for k in ['SJ1111','SJ1110','SJ1111']]
        assert v['judge1']==4 and v['rightHits1']==1
        print('Six-frame offline preview flow OK')

def replay_pair():
    """A only. Read the last crop, simulate one earlier mismatch, then reopen."""
    import hashlib
    from dataclasses import replace
    from verify_preview import read,check
    from test_continuity import SIZE
    data=(Path(os.environ['TEMP'])/'codex-clipboard-9d02ed8c-d6c7-495e-9709-b2caac3dbf89.png').read_bytes()
    assert hashlib.sha256(data).hexdigest()=='557c7f1e9d41728576d4a86e1b155f7ef56b2a02028b5cd07805f7358f361a17'
    with contextlib.redirect_stderr(io.StringIO()):reader=w.LocalTextRecognizer()
    with Image.open(io.BytesIO(data)) as image:
        page=read(image.crop((806,0,1586,934)),reader,10)
    check(page[-2],'SJ1111')
    check(page[-1],'SJ1110',page[-2:-1])
    with tempfile.TemporaryDirectory() as path:
        before=page[:-1]
        before[0]=replace(before[0],message=replace(before[0].message,text='较早一条模拟差异'))
        history=History(Path(path))
        history.accept(1,before[:-1],'base',SIZE)
        assert history.accept(1,before,'append',SIZE)['fresh']==1
        assert history.accept(1,page,'gap',SIZE)['lost']==1
        history=History(Path(path))
        v=history.accept(1,page,'base',SIZE)
        gateway=Offline()
        preview=Session(gateway)
        for _ in range(50):
            _,stats=preview.step(history,1,v,'idle',page)
            if stats['pState']!=1:break
            time.sleep(.01)
        assert stats.get('pPair') and stats['pContext'] and stats['pStock']==2
        assert len(gateway.seen)==1 and gateway.seen[0]['sku']=='SJ1110'
        assert v['fresh']==0 and v['holes1']==1
    print('Local crop replay: verified pair with simulated earlier gap OK')

if __name__=='__main__':
    run()
    if '--local-fixtures' in sys.argv:replay_pair()
