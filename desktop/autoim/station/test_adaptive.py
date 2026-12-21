"""Synthetic window layouts. No real input or desktop access."""
import io
import sys
import unittest
from pathlib import Path
import struct
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch as w
import numpy as np
import cv2


def fake(width,height,left=309,rail=161,top=79,composer=209,font=15,group=1,scale=1,extra=0):
    from PIL import Image,ImageDraw,ImageFont
    import os
    right=width-rail
    bottom=height-composer
    im=Image.new('RGB',(width,height),(245,247,250))
    d=ImageDraw.Draw(im)
    def text(x,y,label,size,c='black',bold=False):
        f=ImageFont.truetype(os.path.join(os.environ['WINDIR'],'Fonts','msyhbd.ttc' if bold else 'msyh.ttc'),size)
        d.text((x,y),label,font=f,fill=c,anchor='lt')
    d.rectangle((60,0,left-1,height-1),fill=(239,243,247))
    d.line((left,0,left,height-1),(222,225,226))
    if rail:d.line((right,top,right,height-1),(224,229,234))
    d.line((left+1,top,width-1,top),(224,229,234))
    d.rounded_rectangle((left+17,bottom,right-17,height-17),6,fill='white',outline=(223,228,232))
    text(left+29,bottom+45,"DO_NOT_READ",13)
    text(left+17,30,w.GROUPS[group-1],18,bold=True)
    h=37+2*font
    start=64+extra*h
    x=128+4*(font-13)
    d.rectangle((65,start,left-4,start+h-1),fill=(55,142,252))
    text(x,start+17,w.GROUPS[group-1],font,'white')
    text(x,start+h+17,w.GROUPS[2-group],font)
    d.ellipse((106,start+h+4,122,start+h+20),'#f94c43')
    text(111,start+h+7,"1",10,"white")
    for i in range(2):
        xx=left+17 if not i else right-17-155
        yy=top+52+66*i
        if not i:text(xx,yy-22,"测试用户",12,"#556475")
        d.rounded_rectangle((xx,yy,xx+155,yy+35),6,fill="#e4e7eb" if not i else "#c8e2ff")
        text(xx+9,yy+10,("北极星只读测试04","北极星右侧测试")[i],font)
    a=np.asarray(im)[:,:,::-1].copy()
    if scale!=1:a=cv2.resize(a,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
    return a


def encode(px,dpi):
    h,b=px.shape[:2]
    return struct.pack("<4sIII",b"WCA9",b,h,dpi)+cv2.cvtColor(px,cv2.COLOR_BGR2BGRA).tobytes()


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path(__file__).with_name("adaptive.py").exists(),"adaptive reader absent")
        import adaptive
        self.a=adaptive

    def test_frame_validation(self):
        for bad in [b"X"*16,struct.pack("<4sIII",b"WCA9",0xffffffff,500,96),
                    struct.pack("<4sIII",b"WCA9",930,720,96)+b"short"]:
            with self.assertRaises(ValueError):
                self.a.receive(io.BytesIO(bad))
        self.assertIsNone(self.a.receive(io.BytesIO(b"")))

    def test_tall_and_narrow(self):
        for width,height,left,rail,top,pad,font,scale in [
             (1080,760,309,161,79,209,13,1),(920,1010,267,161,63,152,15,1),
             (890,968,290,161,79,240,17,1.25),(1240,824,348,181,63,176,13,1.5),
             (820,975,257,0,79,190,15,1),(998,812,281,161,79,200,15,2)]:
            with self.subTest(size=(width,height,scale)):
                image=fake(width,height,left,rail,top,pad,font,scale=scale)
                frame=self.a.receive(io.BytesIO(encode(image,round(scale*96))))
                geom,mask=self.a.locate(frame.pixels)
                self.assertEqual(mask,15)
                b=geom.chat
                self.assertLessEqual(abs(b.top-top-2),2)
                self.assertLessEqual(abs(b.bottom-height+pad+1),2)
                self.assertLessEqual(abs(b.left-left-2),2)
                self.assertLessEqual(abs(b.right-width+rail+1),2)
                self.assertLess(b.bottom,height-pad)
                self.assertLess(geom.listing.right,b.left)

    def test_resize_stability_and_privacy(self):
        calls=[]
        class O:
            def read(self,px,b,**kw):
                calls.append(b)
                if b.top<40:return [NS(text=w.GROUPS[0],score=.99)]
                return ()
        obs=self.a.Adaptive(O())
        for width,height in ((1080,760),(932,960),(1080,760)):
            px=fake(width,height)
            frame=self.a.receive(io.BytesIO(encode(px,96)))
            calls.clear()
            self.assertEqual(obs.sample(frame)["state"],"sizing")
            self.assertEqual(calls,[])
            r=obs.sample(frame)
            self.assertIn(r["state"],("base","reframe"))
            self.assertEqual(r["delta"]["count"],0)
            self.assertTrue(all(b.bottom<height-209 for b in calls))
            self.assertEqual(obs.sample(frame)["state"],"idle")
        calls.clear()
        bad=np.zeros((760,1080,3),np.uint8)
        self.assertEqual(obs.sample(self.a.receive(io.BytesIO(encode(bad,96))))["state"],"layout")
        self.assertEqual(calls,[])

    def test_different_group_headers_preserve_poll_confirmation(self):
        class O:
            name=w.GROUPS[0]
            def read(self,px,b,**kw):
                return [NS(text=self.name,score=.99)] if b.top<40 else ()
        o=O()
        obs=self.a.Adaptive(o)
        for group,top in [(1,79),(2,63),(1,79)]:
            o.name=w.GROUPS[group-1]
            img=self.a.receive(io.BytesIO(encode(fake(1080,760,top=top,group=group),96)))
            if obs.pending is None:
                self.assertEqual(obs.sample(img)["state"],"sizing")
            r=obs.sample(img)
            self.assertNotEqual(r["state"],"sizing")
            self.assertEqual(r["group"],group)
            self.assertEqual(r["visible"]["header"],top)

    def test_missing_composer_and_wrong_group(self):
        px=fake(960,938)
        px[700:,312:789]=245
        self.assertIsNone(self.a.locate(px)[0])
        class Wrong:
            def read(self,px,b,**kw):
                if b.top>50:raise AssertionError("must not read conversation")
                return [NS(text="北极星测试群23",score=.99)]
        obs=self.a.Adaptive(Wrong())
        img=self.a.receive(io.BytesIO(encode(fake(970,840),96)))
        obs.sample(img)
        self.assertEqual(obs.sample(img)["state"],"title")


if __name__=="__main__":
    unittest.main()
