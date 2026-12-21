from pathlib import Path
import contextlib,io,sys,os
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch as w
def fake(groupswap=False):
 a=Image.new('RGB',(1080,760),(245,247,250))
 d=ImageDraw.Draw(a)
 def txt(x,y,t,s=13,c='black',bold=False):
  f=ImageFont.truetype(os.path.join(os.environ['WINDIR'],'Fonts', 'msyhbd.ttc' if bold else 'msyh.ttc'),s)
  d.text((x,y),t,font=f,fill=c,anchor='lt')
 for pos in (79,551): d.line((310,pos,920,pos),(224,229,234))
 for pos in (309,919): d.line((pos,79,pos,551),(224,229,234))
 ids=(1,0) if groupswap else (0,1)
 d.rectangle((65,64,305,126),(55,142,252))
 txt(326,30,w.GROUPS[ids[0]],17,bold=True)
 txt(128,80,w.GROUPS[ids[0]],13,'white')
 txt(128,143,w.GROUPS[ids[1]])
 d.ellipse((105,131,123,149),'#f94c43');txt(111,135,"1",11,"white")
 for i,s in enumerate(["北极星只读测试04","北极星只读测试04","北极星只读测试05","@北极星 请核对","第一行测试\n第二行测试","北极星右侧测试"]):
  left=327 if i<5 else 778
  y=120+64*i+(20 if i==5 else 0)
  if i!=5:txt(left,y-21,"测试用户",12,"#556475")
  d.rounded_rectangle((left,y,left+125,y+33+(20 if i==4 else 0)),5,fill="#e4e7eb" if i!=5 else "#c8e2ff")
  for j,line in enumerate(s.split('\n')):txt(left+9,y+10+20*j,line)
 return w.np.asarray(a)[:,:,::-1].copy()

def check():
    import time
    with contextlib.redirect_stderr(io.StringIO()):
        obs=w.Reader(w.LocalTextRecognizer())
    start=time.perf_counter()
    for second in (False,True):
        px=fake(second)
        frame=obs.sample(px)
        assert frame['state']=='base' and frame['group']==1+int(second)
        assert frame['badge']==2-int(second)
        stats=frame['visible']
        assert stats['count']==6 and stats['repeat']==1
        assert stats['tag4']==2 and stats['tag5']==1
        assert stats['right']==1 and stats['named']==5
        assert stats['lines']==1 and stats['multi']==1 and stats['atText']==1
        for i in range(60):
            r=obs.sample(px)
            assert r['state']=='idle' and r['delta']['count']==0
        w.TITLE.crop(px)[:]=245
        r=obs.sample(px)
        assert r['state']=='title' and not obs.items and not r.get("local") and not r.get("visible")
        p=w.LIST.crop(px)
        p[:]=200
        assert obs.sample(px)['state']=='title'
    print('two synthetic groups, unread badges, 120 still frames, wrong-title guard OK, seconds',round(time.perf_counter()-start,2))


if __name__=='__main__':
    check()
