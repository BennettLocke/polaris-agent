"""Replay real OCR on synthetic frames, never access input devices or remote chats."""
from pathlib import Path
import os,sys,json,subprocess as sp,tempfile
import numpy as np
from PIL import Image,ImageDraw,ImageFont

def run():
    with tempfile.TemporaryDirectory() as tmp:
        cwd=Path(__file__).resolve().parent
        worker=sp.Popen([sys.executable,"-I","-B","-X","utf8","integrated.py"],cwd=cwd,env=dict(os.environ,LOCALAPPDATA=tmp),
                        stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL)
        try:
            sys.path.insert(0,str(cwd))
            from test_adaptive import fake,encode
            def page(group,lines):
                top=79 if group==1 else 63
                p=fake(1080,1290,group=group,top=top)
                p[top+1:1081,310:919]=(250,247,245)
                surface=Image.fromarray(p[:,:,::-1].copy())
                draw=ImageDraw.Draw(surface)
                face=str(Path(os.environ["WINDIR"])/"Fonts/msyh.ttc")
                font=ImageFont.truetype(face,15)
                name=ImageFont.truetype(face,12)
                for i,text in enumerate(lines):
                    y=140+85*i
                    h=36+22*text.count("\n")
                    draw.text((326,y-23),"测试组员",font=name,anchor="lt",fill="#556475")
                    draw.rounded_rectangle((326,y,676 if h>36 else 489,y+h),6,fill="#e4e7eb")
                    for j,line in enumerate(text.splitlines()):
                        draw.text((335,y+10+j*22),line,font=font,anchor="lt",fill="black")
                return encode(np.asarray(surface)[:,:,::-1].copy(),96)

            def step(frame,group):
                worker.stdin.write(frame);worker.stdin.flush()
                p=json.loads(worker.stdout.readline())
                if p["state"]=="sizing":return step(frame,group)
                assert p["state"]=="pending" and p["group"]==group,p.get("state")
                worker.stdin.write(b"Y");worker.stdin.flush()
                r=json.loads(worker.stdout.readline())
                v=r["visible"]
                print(group,r["state"],*[v.get(k,0) for k in ("count","linked","fresh","lost","total1","sample11","longLines","holes1")],flush=True)
                return v

            old=["北极星只读测试%02d"%i for i in (1,2,3,4,4,5,6,7,8,9)]
            assert step(page(1,old),1)["count"]==10
            longer="长文开始\n"+"\n".join("第%02d行自动化联调样本"%i for i in range(12))+"\n长文结束"
            after=old[3:]+[longer]
            full=page(1,after)
            assert step(full,1)["checking"]==1
            v=step(full,1)
            assert v["linked"]==7 and v["fresh"]==1 and v["longLines"]==14 and v["lost"]==0
            assert step(page(2,old[:3]),2)["fresh"]==0
            # Use a separate synthetic group for repeats, then revisit the long frame.
            assert step(full,1)["fresh"]==0
            frame=page(2,old[:3]+["北极星连续测试11"]*2)
            assert step(frame,2)["checking"]==1
            v=step(frame,2)
            assert v["fresh"]==2 and v["total2"]==2 and v["sample11"]==2
            assert step(frame,2)["fresh"]==0
            assert step(full,1)["total1"]==1
            print("Continuity IPC OK")
        finally:
            worker.stdin.close();worker.wait(timeout=10)

if __name__=="__main__":run()
