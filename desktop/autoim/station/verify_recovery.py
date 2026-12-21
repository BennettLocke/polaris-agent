"""Isolated two-pass, three-scroll OCR + IPC check without any desktop interaction."""
import sys,tempfile,subprocess as sp,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image,ImageFont,ImageDraw
import os,cv2,struct
def sample_chat(wi=986):
    from test_adaptive import fake
    p=fake(wi,760,group=2,top=63)
    im=Image.new('RGB',(wi-473,880),(245,247,250))
    d=ImageDraw.Draw(im)
    font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'),15)
    d.rounded_rectangle((15,31,397,733),6,fill='#e4e7eb')
    for n in range(30):
        s='长文开始' if n==0 else '长文结束' if n==29 else '今天测试企业微信消息自动补读'
        d.text((24,40+n*23),'第%02d行 '%(n+1)+s,font=font,anchor='lt',fill='black')
    d.rounded_rectangle((15,797,182,833),6,fill='#e4e7eb')
    d.text((24,804),"北极星只读测试06",font=font,anchor='lt',fill='black')
    return p,np.array(im)[:,:,::-1]

def packet(top,op):
    p[65:550,311:-162]=a[top:top+485]
    return struct.pack("<4sIII",op,p.shape[1],p.shape[0],96)+cv2.cvtColor(p,cv2.COLOR_BGR2BGRA).tobytes()
cases=[(395,b'WCA9'),(395,b'WCA9'),(215,b'WCU2'),(62,b'WCU2'),(0,b'WCU2'),(210,b'WCD2'),(395,b'WCD2'),(395,b'WCA9')]

def run():
    with tempfile.TemporaryDirectory() as tmp:
        for phase in (1,2):
            child=sp.Popen([sys.executable,"-I","-B","-X","utf8","integrated.py"],
                cwd=Path(__file__).resolve().parent,env=dict(os.environ,LOCALAPPDATA=tmp),
                stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL)
            try:
                for i,(top,op) in enumerate(cases):
                    child.stdin.write(packet(top,op));child.stdin.flush()
                    res=json.loads(child.stdout.readline())
                    if i==0:
                        assert res["state"]=="sizing"
                        continue
                    assert res["state"]=="pending" and res["group"]==2
                    child.stdin.write(b"Y");child.stdin.flush()
                    r=json.loads(child.stdout.readline())
                    v=r["visible"]
                    assert not v.get("lost") and not v.get("fresh")
                    if i==1:assert v["tag6"]==1 and v["longCut"]==1
                    if i==6:
                        assert v["backHome"]==1 and v["backPixels"]==395
                        assert v["backRows"]==v["backLong"]==v["backMarks"]==1
                        assert v["backAdded"]==2-phase
                        assert r["histories"][1].count("上屏补读")==1
                        print("OCR IPC phase",phase,"pixels",v["backPixels"],"complete",v["backMarks"],"added",v["backAdded"])
            finally:
                child.stdin.close()
                child.wait(timeout=10)
if __name__=="__main__":
    if len(sys.argv)>1:
        p,a=sample_chat()
        sys.stdout.buffer.write(p.tobytes()+a.tobytes())
    else:
        buf=sp.check_output([sys.executable,"-I","-B","-X","utf8",__file__,"generate"])
        p=np.frombuffer(buf[:986*760*3],np.uint8).reshape(760,986,3).copy()
        a=np.frombuffer(buf[986*760*3:],np.uint8).reshape(880,513,3)
        run()
