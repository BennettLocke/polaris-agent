"""Synthetic WeCom chat pixels only. Never issue native input."""
import sys
import io
from pathlib import Path
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch as w
from autoim.wecom.visual_ocr import TextSpan
from test_adaptive import fake,encode
import numpy as np

class Empty:
    def read(self,*a,**kw):return ()


def chat():
    px=np.full((1450,580,3),(250,247,245),np.uint8)
    rng=np.random.default_rng(721)
    px[75:775,16:387]=(235,231,228)
    for n in range(30):
        y=86+n*23
        px[y:y+14,25:285]=rng.integers(0,230,(14,260,1),dtype=np.uint8)
    px[845:880,16:189]=224
    px[925:961,433:565]=(255,226,200)
    return px

class Words:
    def read(self,px,b,**kw):
        return tuple(TextSpan("第%02d行测试"%i,w.Box(24,86+i*23,285,100+i*23),.99)
                     for i in range(30) if b.top<=86+i*23 and b.bottom>=100+i*23)

class TestRead(unittest.TestCase):
    def test_white_art_and_card(self):
        region=w.Box(0,0,520,1070)
        px=np.full((1070,520,3),(250,247,245),np.uint8)
        px[25:625,16:441]=255
        px[118:320,27:321]=(36,152,245)
        px[330:613,27:226]=(36,152,245)
        px[330:613,232:431]=(36,152,245)
        rows=w.read_chat(px,Empty(),region)[0]
        self.assertEqual([x.message.kind for x in rows],["IMAGE_CANDIDATE"])
        # Compressed preview with off-white seams, still a single complete card.
        panel=px[25:625,16:441]
        panel[panel.min(2)>=253]=251
        rows=w.read_chat(px,Empty(),region)[0]
        self.assertEqual([x.message.kind for x in rows],["IMAGE_CANDIDATE"])
        px[25:625,16:441]=255
        px[125:155,40:74]=(30,168,250)
        self.assertEqual(w.metrics(w.read_chat(px,Empty(),region)[0])["image"],0)

    def test_long_body_and_crop(self):
        region=w.Box(0,0,580,800)
        rows=w.read_chat(chat(),Words(),region)[0]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].message.text.splitlines(),["第%02d行测试"%n for n in range(30)])
        self.assertFalse(w.read_chat(chat(),Words(),w.Box(0,0,580,535))[0])

    def test_registration_and_no_repeats(self):
        from recovery import shift,Book
        a=chat()
        self.assertEqual(shift(a[400:1000],a[200:800]),200)
        self.assertIsNone(shift(a[400:1000],np.zeros_like(a[400:1000])))
        repeated=np.tile(a[80:103],(24,1,1))
        self.assertEqual(shift(repeated,repeated),0)
        self.assertIsNone(shift(repeated,np.roll(repeated,11,axis=0)))
        book=Book(a[400:1000])
        self.assertEqual(book.add(a[200:800]),200)
        self.assertEqual(book.add(a[:600]),200)
        self.assertEqual(book.add(a[:600]),0)
        self.assertFalse(book.home(a[:600]))
        self.assertTrue(book.home(a[400:1000]))
        self.assertTrue(np.array_equal(book.pixels[:,:-12],a[:1000,:-12]))
        rows=book.older(Words())
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0].message.text.splitlines()),30)

    def test_banner_does_not_obscure_composer(self):
        import adaptive
        p=fake(986,1400,top=63)
        p[340:930,326:745]=255
        p[438:630,330:738]=(36,151,253)
        p[650:917,330:736]=(36,151,253)
        geo,mask=adaptive.locate(p)
        self.assertEqual(mask,15)
        self.assertEqual(geo.chat.bottom,1190)

    def test_full_height_body_preserves_geometry(self):
        import adaptive
        p=fake(986,760,top=63)
        p[65:550,326:709]=(235,231,228)
        geo,mask=adaptive.locate(p)
        self.assertEqual(mask,15)
        self.assertEqual(geo.chat.left,311)

    def test_small_wheel_steps_across_entire_viewport(self):
        from recovery import Book
        a=chat()
        book=Book(a[515:985])
        for i in range(1,13):
            top=515-i*41
            self.assertEqual(book.add(a[top:top+470]),41)
        self.assertGreater(book.offset,book.base.shape[0])
        self.assertTrue(book.home(a[515:985]))
        self.assertTrue(np.array_equal(book.pixels,a[23:985]))

    def test_store_backfill(self):
        from integrated import Ledger
        import recovery
        with tempfile.TemporaryDirectory() as tmp:
            a=chat()
            b=recovery.Book(a[400:1000])
            b.add(a[200:800]);b.add(a[:600])
            rows=b.older(Words())
            path=Path(tmp)/"db"
            store=Ledger(path)
            self.assertEqual(store.backfill(1,rows),1)
            self.assertFalse(store.data["groups"])
            self.assertIn("补读",store.latest(1))
            self.assertNotIn("行测试".encode(),path.read_bytes())
            self.assertEqual(Ledger(path).backfill(1,rows),0)

    def test_header_and_guard(self):
        import adaptive
        from types import SimpleNamespace as NS
        class O:
            def read(self,px,b,**kw):
                if b.top<40:return [NS(text=w.GROUPS[0],score=.99)]
                return ()
        a=adaptive.Adaptive(O())
        raw=encode(fake(1080,760),96)
        frame=adaptive.receive(io.BytesIO(raw))
        a.sample(frame);a.sample(frame)
        wrong=adaptive.receive(io.BytesIO(b"WCU2"+raw[4:]))
        self.assertFalse(a.sample(wrong).get("group"))

if __name__=="__main__":unittest.main()
