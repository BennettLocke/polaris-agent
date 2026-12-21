"""Synthetic OCR of an unread badge, questions, @ and agent intervention."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_groups import image,os,Image,ImageDraw,ImageFont,adaptive,Registry,NAMES,w,contextlib,io
from advice import advance
import cv2


def run():
    with contextlib.redirect_stderr(io.StringIO()):reader=w.LocalTextRecognizer()
    a=adaptive.Adaptive(reader,Registry(NAMES,[1,2,3]))
    frame=image(1,[2,3])
    cv2.circle(frame.pixels,(117,211),9,(63,65,246),-1)
    surface=Image.fromarray(frame.pixels[:,:,::-1].copy())
    d=ImageDraw.Draw(surface)
    face=str(Path(os.environ["WINDIR"])/"Fonts/msyh.ttc")
    for i,text in enumerate(["请问还有现货吗？","@北极星  请核对","已经处理"]):
        x,y=(326 if i!=2 else 730),300+80*i
        if i<2:d.text((x,y-22),"模拟客户",font=ImageFont.truetype(face,12),anchor="lt",fill="#556475")
        d.rounded_rectangle((x,y,x+166,y+35),6,fill="#c8e2ff" if i==2 else "#e4e7eb")
        d.text((x+9,y+10),text,font=ImageFont.truetype(face,15),anchor="lt",fill="black")
    frame.pixels[:]=__import__("numpy").asarray(surface)[:,:,::-1]
    a.sample(frame)
    out=a.sample(frame)
    v=out["visible"]
    print("OCR",out["group"],out["targetGroup"],out["badge"],v["count"],v["mention"],v["out"])
    assert out["group"]==1 and out["targetGroup"]==out["badge"]==3 and v["priority"]==1
    assert v["count"]==5 and v["out"]==2
    q,at,human=a.items[-3:]
    waiting=advance({},[q],100,5)
    assert waiting["code"]==1 and waiting["deadline"]==400
    assert advance(waiting,[],399,5,tick=True)["code"]==1
    assert advance(waiting,[],400,5,tick=True)["code"]==3
    mention=advance(waiting,[at],130,5)
    assert mention["code"]==2
    replied=advance(mention,[human],138,5)
    assert replied["code"]==4 and replied["right"]==1
    assert advance(replied,[],410,5,tick=True)["timeouts"]==0
    print("Unread priority, mention, 300-second clock and cancellation OK")

if __name__=="__main__":run()
