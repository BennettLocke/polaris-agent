"""Test stable anchors, ambiguous inputs and sealed per-group checkpoints."""
import tempfile
import unittest
import sys
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent))
from integrated import Ledger,History,w

SIZE=[1280,1400,96,309,1119,1191,79]

def rows(*texts,top=95,sender="模拟用户"):
    out=[]
    for n,s in enumerate(texts):
        y=top+n*72
        msg=NS(text=s,sender_name=sender,direction="INBOUND",kind="TEXT",method="BUBBLE",
               box=w.Box(326,y,526,y+36))
        out.append(NS(message=msg,media_pixels=None))
    return out

class TestFlow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'one.db'
        self.store=Ledger(self.path)

    def accept(self,x,state="base",marks=None):
        return self.store.accept(1,x,state,layout=SIZE,marks=marks)

    def test_large_roll_with_partial_first_name_and_ocr_variation(self):
        before=["甲","乙","丙","03","04","04","05","提醒","两行","最后"]
        self.accept(rows(*before),marks=before)
        after=before[3:]+["长文开始"+"内容"*220+"长文结束"]
        now=rows(*after)
        now[0].message.sender_name=""
        now[3].message.text="O5"
        r=self.accept(now,"gap",after)
        self.assertEqual((r["fresh"],r["lost"],r["linked"],r["visual"]),(1,0,7,1))
        self.assertEqual(self.store.events[-1]["n"],1)
        self.assertEqual(self.store.backfill(1,rows("甲","乙","丙")),0)
        self.assertEqual(self.accept(rows(*after),"same",after)["fresh"],0)
        self.assertEqual(self.store.count,2)

    def test_repeated_content_is_occurrence_based(self):
        self.accept(rows("早","起"))
        r=self.accept(rows("早","起","重复","重复"),"append")
        self.assertEqual(r["fresh"],2)
        r=self.accept(rows("早","起","重复","重复"),"same")
        self.assertEqual((r["fresh"],r["total1"]),(0,2))
        s=Ledger(self.path)
        self.assertEqual(s.accept(1,rows("早","起","重复","重复"),"base",layout=SIZE)["total1"],2)
        self.assertEqual(s.backfill(1,rows("重复","重复")),2)
        self.assertEqual(s.backfill(1,rows("重复","重复")),0)

    def test_switch_and_restart_are_different(self):
        h=History(self.path.parent)
        h.accept(1,rows("A","B","C"),"base",SIZE)
        h.accept(2,rows("A","B","C"),"base",SIZE)
        r=h.accept(1,rows("B","C","D"),"base",SIZE)
        self.assertEqual((r["fresh"],r["total1"],r["total2"]),(1,1,0))
        h=History(self.path.parent)
        r=h.accept(1,rows("B","C","D","E"),"base",SIZE)
        self.assertEqual((r["fresh"],r["possible"],r["total1"]),(0,1,1))

    def test_unverified_gap_resolved_on_backfill(self):
        self.accept(rows("甲","乙","丙"))
        r=self.accept(rows("戊","己"),"gap")
        self.assertEqual((r["holes"],r["fresh"],r["lost"]),(1,0,1))
        self.assertEqual(self.store.backfill(1,rows("乙","丙","丁")),1)
        r=self.accept(rows("戊","己"),"same")
        self.assertEqual((r["holes"],r["fixed"],r["fresh"],r["pending1"]),(0,1,0,3))
        self.assertEqual(self.store.backfill(1,rows("乙","丙","丁")),0)
        self.assertEqual(self.accept(rows("戊","己"),"same")["pending1"],3)
        self.assertEqual(Ledger(self.path).data["groups"]["1"]["holes"],0)

    def test_uncertain_sender_and_repeated_anchors(self):
        self.accept(rows("a","b","c"),marks=["A","B","C"])
        changed=rows("b","c","d",sender="另一人")
        self.assertEqual(self.accept(changed,"gap",["B","C","D"])["fresh"],0)
        self.accept(rows("前","同","同"),"gap")
        x=self.accept(rows("同","同","新"),"shift")
        self.assertEqual(x["fresh"],0)
        self.assertGreater(x["holes"],0)

    def test_earlier_page_cannot_create_new_rows(self):
        self.accept(rows("甲","乙","丙","丁"))
        self.assertEqual(self.accept(rows("乙","丙","丁","戊"),"shift")["fresh"],1)
        self.assertEqual(self.accept(rows("甲","乙","丙","丁"),"scroll")["fresh"],0)
        self.assertEqual(self.accept(rows("乙","丙","丁","戊"),"base")["fresh"],0)
        self.assertEqual(self.store.count,2)
        self.assertEqual(self.store.backfill(1,rows("之前","甲")),1)
        self.assertEqual(self.store.backfill(1,rows("之前","甲")),0)

    def test_confirm_after_second_capture_and_skip_glitches(self):
        h=History(self.path.parent)
        def show(values,kind):
            return h.observe(1,rows(*values),kind,SIZE,[],True)
        show(["A","B","C"],"base")
        self.assertEqual(show(["P","Q"],"gap")["checking"],1)
        self.assertEqual(show(["A","B","C"],"gap")["holes"],0)
        self.assertEqual(show(["B","C","D","D"],"gap")["checking"],1)
        got=show(["B","C","D","D"],"idle")
        self.assertEqual((got["fresh"],got["linked"],got["holes"]),(2,2,0))
        self.assertEqual(show(["B","C","D","D"],"idle")["fresh"],0)
        self.assertEqual(show([],"gap")["checking"],1)
        self.assertEqual(show([],"idle")["blind"],1)
        self.assertEqual(show(["B","C","D","D"],"base")["total1"],2)

    def test_repeat_following_long_ocr_drift(self):
        first="长文开始"+"一个足够长的段落"*17+"长文结束"
        second=first.replace("段落","段洛",1)
        self.accept(rows("a","b","c",first))
        current=rows("b","c",second,"11","11")
        r=self.accept(current,"gap")
        self.assertEqual((r["linked"],r["fresh"],r["lost"]),(3,2,0))
        # A different number is never tolerated on a merely similar long text.
        other=rows("b","c",second+"129","12")
        self.assertEqual(self.accept(other,"gap")["fresh"],0)

    def test_stored_gap_can_be_reviewed_with_independent_anchors(self):
        from continuity import recover_link
        a,b,c,d,e=[["body"+str(i),"user"] for i in range(5)]
        self.assertEqual(recover_link([a,b,c,d,e],[b,c,d,["drift","user"],a,a]),0)
        self.assertEqual(recover_link([a,b,c,d,e],[b,c,d,e,a,a]),4)
        self.assertEqual(recover_link([a,b,c],[b,["change","user"],a]),0)
        self.assertEqual(recover_link([a,b,c,d],[a,b,["body2","other"],d,a]),0)

    def test_long_anchor_and_repeated_names_in_moving_frame(self):
        prose="长文开始"+"内容"*122+"长文结束"
        old=rows(prose,top=740)
        old[0].message.box=w.Box(326,740,1022,1148)
        self.accept(old,marks=[("A","who")])
        after=rows(prose+"。","11","11",top=540)
        after[0].message.box=w.Box(326,540,1022,948)
        after[1].message.box=w.Box(326,1000,470,1035)
        after[2].message.box=w.Box(326,1079,470,1114)
        marks=[("A","who"),("B","name"),("B","name")]
        r=self.accept(after,"gap",marks)
        self.assertEqual((r["fresh"],r["linked"],r["holes"]),(2,1,0))
        now=rows(prose,"11","11",prose,top=100)
        for row,pos in zip(now,[100,560,639,718]):
            row.message.box=w.Box(326,pos,1022 if pos in (100,718) else 470,pos+(408 if pos in (100,718) else 35))
        now[0].message.sender_name=now[1].message.sender_name=""
        now[2].message.sender_name="识别差异"
        r=self.accept(now,"gap",marks+[("A","name")])
        self.assertEqual((r["fresh"],r["linked"],r["holes"],r["total1"]),(1,3,0,3))

    def test_reconcile_checkpoint_only_once(self):
        a="长文"*80+"旧"
        b="长文"*80+"变"
        self.accept(rows("前","甲","乙","丙",a))
        from unittest.mock import patch
        from continuity import Link
        with patch("integrated.link",return_value=Link()):
            self.accept(rows("甲","乙","丙",b,"同","同"),"gap")
        self.assertEqual(self.store.data["groups"]["1"]["holes"],1)
        self.store=Ledger(self.path)
        r=self.accept(rows(b,"同","同","新"))
        self.assertEqual((r["holes"],r["fixed"],r["reviewed"],r["possible"],r["pending1"],r["fresh"]),(0,1,2,1,3,0))
        self.store=Ledger(self.path)
        self.assertEqual(self.accept(rows(b,"同","同","新"))["pending1"],3)

    def test_scan_only_as_needed(self):
        from integrated import needs_scan
        self.assertFalse(needs_scan({"holes":0,"restored":1},{"cut":1}))
        self.assertTrue(needs_scan({"scanGap":1},{}))
        self.assertTrue(needs_scan({"fresh":2},{"longCut":1}))
        self.assertFalse(needs_scan({"checking":1},{"longCut":1}))

    def test_verified_home_after_new_message(self):
        from recovery import Book
        import numpy as np
        p=np.random.default_rng(81).integers(0,255,(900,400,3),dtype=np.uint8)
        book=Book(p[:600])
        self.assertFalse(book.arrived(p[150:750],False))
        self.assertTrue(book.arrived(p[150:750],True))
        self.assertFalse(book.arrived(p[300:900],True))
        self.assertFalse(book.arrived(np.zeros_like(p[:600]),True))

    def test_top_divider_above_dense_bubble(self):
        from test_adaptive import fake
        import adaptive
        p=fake(1280,1400)
        p[80:455,326:1000]=(235,231,228)
        p[82:88,341:1030]=65
        geo,mask=adaptive.locate(p)
        self.assertEqual(mask,15)
        self.assertEqual(geo.chat.top,81)
        p[79,310:]=(250,247,245)
        self.assertIsNone(adaptive.locate(p)[0])

    def test_same_text_in_two_groups_no_cross_dedup(self):
        h=History(self.path.parent)
        for i in [1,2]:
            h.accept(i,rows("甲","乙"),"base",SIZE)
            self.assertEqual(h.accept(i,rows("甲","乙","同文","同文"),"append",SIZE)["fresh"],2)
            self.assertEqual(h.stores[i-1].backfill(i,rows("更早")),1)
        self.assertEqual(h.stores[0].backfill(1,rows("更早")),0)
        self.assertEqual(h.stores[1].backfill(2,rows("更早")),0)

    def test_partial_frame_not_confirmed_as_tail(self):
        self.accept(rows("甲","乙","丙","丁"))
        x=self.accept(rows("甲","丙","丁","新"),"gap")
        self.assertEqual((x["fresh"],x["lost"]),(0,1))
        self.assertEqual(self.accept(rows("甲","丙","丁","新"),"same")["holes"],1)
        self.assertEqual(self.store.backfill(1,rows("无关")),1)
        self.assertEqual(self.accept(rows("甲","丙","丁","新"),"same")["holes"],1)

if __name__=="__main__":unittest.main()
