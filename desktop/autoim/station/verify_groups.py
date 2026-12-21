"""Real AutoIM OCR on artificial group labels and messages. Never contacts a client."""
from pathlib import Path
import sys,os,io,tempfile,contextlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_adaptive import encode,fake
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import watch as w
import adaptive
from integrated import Registry,History,archive,freeze

NAMES=list(w.GROUPS)+["北极星测试群3"]


def image(active,options):
    arr=fake(1080,860)
    surface=Image.fromarray(arr[:,:,::-1].copy())
    d=ImageDraw.Draw(surface)
    def text(x,y,s,size=15,color="black",bold=False):
        font=ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/("msyhbd.ttc" if bold else "msyh.ttc")),size)
        d.text((x,y),s,font=font,fill=color,anchor="lt")
    d.rectangle((60,64,308,859),fill=(239,243,247))
    d.rectangle((310,5,915,72),fill=(245,247,250))
    text(326,30,NAMES[active-1],18,bold=True)
    d.rectangle((65,64,305,130),fill=(55,142,252))
    text(136,81,NAMES[active-1],color="white")
    for index,g in enumerate(options):
        text(136,148+index*67,NAMES[g-1])
    return adaptive.receive(io.BytesIO(encode(np.asarray(surface)[:,:,::-1].copy(),96)))


def run():
    with contextlib.redirect_stderr(io.StringIO()):reader=w.LocalTextRecognizer()
    with tempfile.TemporaryDirectory() as root:
        root=Path(root)
        (root/"groups.dat").write_bytes(freeze(dict(names=NAMES,enabled=[1,2,3])))
        registry=Registry.load(root)
        h=History(root,registry)
        a=adaptive.Adaptive(reader,registry)
        for g,options,target in [(1,[2,3],2),(2,[1,3],3),(3,[2,1],1),(1,[2,2],0)]:
            frame=image(g,options)
            o=a.sample(frame)
            if o["state"]=="sizing":o=a.sample(frame)
            assert o.get("group")==g,(o.get("state"),g)
            v=o["visible"]
            print(g,o.get("targetGroup"),v.get("labelRead"),v.get("selfCount"),flush=True)
            assert o.get("targetGroup")==target
            assert v["labelRead"]==v["selfCount"]==1 and v["senderUnknown"]==0
            assert a.items[0].message.sender_name=="测试用户"
            h.accept(g,a.items,"base",[1080,860,96],a.marks)
        assert len(list(root.glob("*.sqlite3")))==3
        for g in (1,2,3):
            assert "测试用户" in archive(root,registry,g,"测试用户",0)["text"]
            assert "本机账号" in archive(root,registry,g,"本机账号",0)["text"]
        print("3 groups, 2 sender types, duplicate target rejection, archives OK")

if __name__=="__main__":run()
