"""Offline only. No desktop or customer data."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path(__file__).with_name("watch.py").is_file(), "continuous reader missing")
        import watch as w
        self.w = w

    def msg(self, s, y, direction="INBOUND", kind="TEXT", name="测试"):
        w = self.w
        return w.MonitoredMessage(w.VisibleMessageObservation(
            1, w.Box(327, y, 451, y+32), direction, kind, s, "", None, None, "CANDIDATE", (), (),
            sender_name=name))

    def test_initial_no_replay_and_burst(self):
        w = self.w
        t = w.Track()
        old = [self.msg("旧", 120), self.msg("相同", 180)]
        self.assertEqual(t.update(1, old)[1], [])
        more = old + [self.msg("相同", 245),self.msg("相同", 305), self.msg("下一个",375)]
        state, delta = t.update(1, more)
        self.assertEqual((state, len(delta)), ("append", 3))
        self.assertEqual(t.update(1, more)[1], [])
        self.assertEqual(t.update(2, more)[1], [])
        self.assertEqual(t.update(1, more)[1], [])

    def test_moved_ambiguous_and_attachment(self):
        w = self.w
        f = lambda text: [self.msg(x, 110+i*65) for i,x in enumerate(text)]
        t = w.Track()
        t.update(1,f("ABC"))
        self.assertEqual(t.update(1,f("BCD"))[0],"shift")
        self.assertEqual(t.update(1,f("XYZ"))[0],"gap")
        t.update(1,f("ABB"))
        self.assertEqual(t.update(1,f("BBC"))[1],[])
        t.update(1,f("ABC"))
        self.assertEqual(t.update(1,f("BCD"), away=True)[1],[])
        self.assertEqual(t.update(1,f("XYZ"))[1],[])
        self.assertEqual(t.update(1, [self.msg("更改", 110)])[1], [])

    def test_real_burst_loses_top_sender_label(self):
        t=self.w.Track()
        def frame(nums,start=180,top="测试"):
            return [self.msg("北极星只读测试%02d"%n,start+80*i,name="测试" if i else top)
                    for i,n in enumerate(nums)]
        t.update(1,frame([1,2,3,4]))
        state,delta=t.update(1,frame([2,3,4,4]))
        self.assertEqual((state,len(delta)),("shift",1))
        tail=frame([2,3,4,4,5],100,"")
        state,delta=t.update(1,tail)
        self.assertEqual((state,len(delta)),("shift",1))
        self.assertEqual(self.w.metrics(delta)["tag5"],1)
        self.assertEqual(t.update(1,tail)[1],[])
        t.update(1,frame([2,3,4,4]))
        self.assertEqual(t.update(1,frame([2,3,4,4,5],100,"其他人"))[1],[])
        t.update(1,frame([2,3,4,4]))
        self.assertEqual(t.update(1,frame([2,3,4,4,5],151,""))[1],[])

    def test_changed_name_is_not_ignored(self):
        t=self.w.Track()
        t.update(1,[self.msg("A",200),self.msg("B",290),self.msg("C",380)])
        after=[self.msg("A",110),self.msg("B",200,name=""),self.msg("C",290),self.msg("D",380)]
        self.assertEqual(t.update(1,after)[1],[])

    def test_classification_and_anonymity(self):
        import json
        m = self.msg
        rows = [m("@北极星 请核对",100),m("第一行\n第二行",156),m("@北极星",215,"OUTBOUND"),
                m("客户隐私",270,kind="COMPLEX_CANDIDATE"),m("文档名",338,kind="FILE"),
                m("",405,kind="IMAGE"),m("@北极星测试群",465),m("邮件a@北极星",506)]
        a = self.w.metrics(rows)
        self.assertEqual([a[k] for k in ("mention","multi","out","in","file","image","complex","named")],
                         [1,1,1,7,1,1,1,7])
        self.assertTrue(all(type(v) is int for v in a.values()))
        self.assertNotIn("隐私", json.dumps(a,ensure_ascii=False))
        self.assertEqual(self.w.metrics([m("北极星只读测试04",123),m("北极星只读测试04",202)])["tag4"],2)

    def test_gates(self):
        w = self.w
        self.assertEqual(w.group("北极星测试群2",.99),2)
        for s in ("北极星测试群1","北极星测试群(2)","北极星","普通群","北极星测试二群"):
            self.assertEqual(w.group(s,.99),0)
        self.assertEqual(w.group("北极星测试群",.56),0)
        self.assertFalse(w.layout(w.np.zeros((760,1080,3),dtype="uint8")))
        self.assertIsNone(w.unpack(b""))

    def test_compact_and_external_headers(self):
        w=self.w
        for top in (63,79):
            px=w.np.full((760,1080,3),250,dtype="uint8")
            px[top,310:920]=234
            px[551,310:920]=232
            px[top:551,309]=226
            px[top:551,919]=234
            self.assertTrue(w.layout(px))
            px[551,310:920]=250
            self.assertFalse(w.layout(px))

    def test_detected_header_bounds_ocr_and_draft(self):
        from types import SimpleNamespace as NS
        w=self.w
        calls=[]
        class Reader:
            def read(self,px,box,**kw):
                calls.append(box)
                return (NS(text="北极星测试群2",score=.99),) if box==w.TITLE else ()
        px=w.np.full((760,1080,3),250,dtype="uint8")
        px[63,310:920]=234
        px[551,310:920]=232
        px[63:551,309]=226
        px[63:551,919]=234
        watcher=w.Reader(Reader())
        self.assertEqual(watcher.sample(px)["group"],2)
        self.assertEqual(calls,[w.TITLE,w.Box(311,65,918,550)])
        calls.clear()
        px[551,310:920]=250
        self.assertEqual(watcher.sample(px)["state"],"layout")
        self.assertFalse(calls)

    def test_visible_mention_gap(self):
        w=self.w
        msg=self.msg("@北极星请核对",160).message
        self.assertTrue(hasattr(w,"has_space_after_mention"))
        px=w.np.full((760,1080,3),240,dtype="uint8")
        px[168:182,337:397]=10
        px[168:182,405:450]=10
        self.assertTrue(w.has_space_after_mention(px,msg))
        px[168:182,397:405]=10
        self.assertFalse(w.has_space_after_mention(px,msg))

    def test_short_retry_only_for_bubbles(self):
        from types import SimpleNamespace as NS
        w=self.w
        raw=self.msg("",160,kind="UNKNOWN").message
        raw=w.replace(raw,status="OCR_UNCERTAIN")
        class OCR:
            def read(self,*args,**kwargs):
                return [NS(score=.92,text="@北极星请核对")]
        px=w.np.full((760,1080,3),240,dtype="uint8")
        self.assertTrue(hasattr(w,"retry_line"))
        found=w.retry_line(px,OCR(),raw)
        self.assertEqual(found.text,"@北极星请核对")
        self.assertEqual(w.metrics([w.MonitoredMessage(found)])["atText"],1)
        self.assertEqual(w.metrics([w.MonitoredMessage(found)])["mention"],0)
        for patch in (dict(direction="UNKNOWN"),dict(kind="IMAGE"),dict(viewport_limit="TOP_VIEWPORT_CLIPPED")):
            bad=w.replace(raw,**patch)
            self.assertEqual(w.retry_line(px,OCR(),bad).text,"")

    def test_image_candidate_is_not_a_text_card(self):
        w=self.w
        b=w.Box(327,100,515,255)
        m=w.replace(self.msg("",100,kind="UNKNOWN").message,box=b,status="OCR_UNCERTAIN")
        self.assertTrue(hasattr(w,"image_candidate"))
        p=w.np.full((760,1080,3),228,dtype="uint8")
        tile=b.crop(p)
        self.assertFalse(w.image_candidate(p,m))
        for i in range(15,145,23):
            w.cv2.putText(tile,"text contents",(9,i),0,.48,(30,30,30),1)
        self.assertFalse(w.image_candidate(p,m))
        tile[:]=w.cv2.resize(w.np.random.default_rng(34).integers(0,240,(20,24,3),dtype="uint8"),
                              (b.width,b.height))
        self.assertTrue(w.image_candidate(p,m))
        item=w.replace(m,kind="IMAGE_CANDIDATE")
        a=w.MonitoredMessage(item,w.np.zeros((32,32,3),dtype="uint8"))
        b=w.MonitoredMessage(item,w.np.full((32,32,3),255,dtype="uint8"))
        self.assertTrue(w.overlap([a],[a]))
        self.assertFalse(w.overlap([a],[b]))
        for patch in (dict(kind="FILE"),dict(kind="COMPLEX_CANDIDATE"),
                      dict(direction="UNKNOWN"),dict(viewport_limit="TOP_VIEWPORT_CLIPPED")):
            self.assertFalse(w.image_candidate(p,w.replace(m,**patch)))

    def test_smooth_artwork_not_three_independent_messages(self):
        w=self.w
        class Blank:
            def read(self,*args,**kwargs):return ()
        px=w.np.full((760,1080,3),(250,247,245),dtype="uint8")
        px[140:395,327:510]=255
        px[172:265,333:460]=(40,160,230)
        px[268:390,333:414]=(40,160,230)
        px[268:390,418:505]=(40,160,230)
        items,_,_,_=w.read_chat(px,Blank())
        self.assertEqual([i.message.kind for i in items],["IMAGE_CANDIDATE"])
        px[140:395,327:510]=255
        px[168:182,425:443]=(40,160,230)
        items,_,_,_=w.read_chat(px,Blank())
        self.assertEqual(w.metrics(items)["image"],0)

    def test_side_labels(self):
        w=self.w
        np=w.np
        a=np.full((760,1080,3),245,dtype="uint8")
        a[64:127,65:305] = [252,142,55]
        rng=np.random.default_rng(0)
        letters=rng.random((12,65))>.55
        a[80:92,128:193][letters]=255
        a[143:155,128:193][letters]=15
        w.cv2.circle(a,(114,140),9,(67,76,249),-1)
        w.cv2.line(a,(114,136),(114,144),(255,255,255),2)
        from types import SimpleNamespace as NS
        class Reader:
            def read(self, *args,**kwargs):return [NS(score=.99,text="北极星测试群2")]
        self.assertEqual(w.badges(a,Reader(),1),2)
        # A narrow label crop can lose the last glyph. A wider reread must still match in full.
        class RetryReader:
            def read(self, px,box,**kwargs):
                return [NS(score=.98,text="北极星测试群2" if box.width>97 else "北极星测试群")]
        self.assertEqual(w.badges(a,RetryReader(),1),2)
        class WrongReader:
            def read(self,*args,**kwargs):
                return [NS(score=.99,text="北极星测试群2A")]
        self.assertEqual(w.badges(a,WrongReader(),1),0)
        a[143:155,128:193]=235
        self.assertEqual(w.badges(a,Reader(),1),0)

    def test_no_active_control(self):
        import re
        root = Path(__file__).parent
        s = "\n".join((root/n).read_text("utf8") for n in ("watch.py","Watch.cs"))
        self.assertNotRegex(s, re.compile(r"Clipboard|SendKeys|SetForegroundWindow|PostMessage|SendMessage|SendInput|mouse_event|keybd_event|OpenProcess\(|WriteProcessMemory|CopyFromScreen|cv2.imwrite|\.Save\(|System\.Net",re.I))


if __name__ == "__main__":
    unittest.main()
