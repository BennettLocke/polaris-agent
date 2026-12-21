"""Offline checks, use a fresh current-user encrypted store. Never inspect the user's desktop."""
import unittest
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent))


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path(__file__).with_name("integrated.py").exists(),"missing station reader")
        import integrated as i
        self.i=i
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"reader.cache"

    def rows(self,*values):
        return [NS(message=NS(text=x,sender_name="模拟成员",direction="INBOUND",kind="TEXT",
            method="TEST",box=self.i.w.Box(327,130+70*n,470,166+70*n)),media_pixels=None)
            for n,x in enumerate(values)]

    def test_baseline_session_restore_duplicates(self):
        a=self.i.Ledger(self.path)
        self.assertEqual(a.accept(1,self.rows("甲","乙"),"base")["fresh"],0)
        self.assertEqual(a.accept(1,self.rows("甲","乙","乙","丙"),"append")["fresh"],2)
        b=self.i.Ledger(self.path)
        x=b.accept(1,self.rows("甲","乙","乙","丙"),"base")
        self.assertEqual((x["fresh"],x["restored"],x["total1"]),(0,1,2))
        y=b.accept(2,self.rows("甲","乙","乙","丙"),"base")
        self.assertEqual(y["total2"],0)
        z=b.accept(1,self.rows("乙","丙","丁"),"base")
        self.assertEqual(z["possible"],1)
        self.assertEqual(b.accept(1,self.rows("乙","丙","丁"),"same")["fresh"],0)

    def test_scroll_gap_and_replay(self):
        a=self.i.Ledger(self.path)
        a.accept(1,self.rows("甲","乙","丙"),"base")
        self.assertEqual(a.accept(1,self.rows("上","下"),"scroll")["fresh"],0)
        x=a.accept(1,self.rows("甲","乙","丙","丁"),"base")
        self.assertEqual(x["possible"],1)
        self.assertEqual(a.accept(1,self.rows("新页面"),"gap")["fresh"],0)
        self.assertEqual(a.accept(1,self.rows("甲","乙","丙","丁"),"base")["fresh"],0)
        self.assertEqual(a.accept(0,self.rows("无授权"),"base")["fresh"],0)

    def test_local_sealing_and_expiry(self):
        i=self.i
        ledger=i.Ledger(self.path)
        ledger.accept(1,self.rows("敏感示例文本"),"base",now=1700000000)
        self.assertNotIn("敏感示例文本".encode(),self.path.read_bytes())
        self.assertNotIn(b"sender",self.path.read_bytes())
        ledger=i.Ledger(self.path)
        r=ledger.accept(1,self.rows("新基线"),"base",now=1700000000+8*86400)
        self.assertEqual((r["restored"],r["fresh"]),(0,0))
        self.path.write_bytes(b"broken")
        with self.assertRaises(Exception):
            i.Ledger(self.path)
        self.assertEqual(self.path.read_bytes(),b"broken")

    def test_changed_identity_and_mentions(self):
        a=self.i.Ledger(self.path)
        rows=self.rows("@北极星 请核对","普通行")
        x=a.accept(1,rows,"base")
        self.assertEqual(x["people"],1)
        rows[1].message.sender_name="另一成员"
        rows+=self.rows("追加")
        self.assertEqual(a.accept(1,rows,"append")["fresh"],0)
        r=a.accept(1,rows,"same")
        self.assertEqual(r["people"],2)
        self.assertEqual(r["verified"],0)

    def test_worker_restart_during_resize_keeps_layout_evidence(self):
        root=self.path.parent
        a=self.i.History(root)
        a.accept(1,self.rows("乙","丙"),"base",layout=[1080,760,96])
        a.accept(2,self.rows("丁","戊"),"base",layout=[1080,760,96])
        b=self.i.History(root)
        for group,seq in ((1,("甲","乙","丙")),(2,("戊",))):
            r=b.accept(group,self.rows(*seq),"base",layout=[1280,1400,96])
            self.assertEqual((r["restored"],r["lost"],r["fresh"],r["possible"]),(1,0,0,0))
            self.assertIn("布局重建",b.views()[group-1])
        # An identical page still needs to update the layout for the next worker.
        b.accept(1,self.rows("甲","乙","丙"),"reframe",layout=[1060,900,96])
        c=self.i.History(root)
        r=c.accept(1,self.rows("陌生一页"),"base",layout=[1060,900,96])
        self.assertEqual(r["lost"],1)

    def test_static_capture_safety(self):
        import re
        src=Path(__file__).with_name("integrated.py").read_text("utf8")
        self.assertNotRegex(src,re.compile("win32api|SendKeys|Clipboard|pyautogui|requests|urllib|wxwork.exe|socket.connect|cv2.imwrite",re.I))

    def test_taller_view_does_not_count_existing_history(self):
        a=self.i.Ledger(self.path)
        a.accept(1,self.rows("乙","丙"),"base")
        b=a.accept(1,self.rows("甲","乙","丙"),"reframe")
        self.assertEqual((b["fresh"],b["possible"],b["lost"]),(0,0,0))
        self.assertIn("布局",a.latest(1))
        c=a.accept(1,self.rows("甲","乙","丙","丁"),"append")
        self.assertEqual(c["fresh"],1)

    def test_independent_encrypted_history(self):
        self.assertTrue(hasattr(self.i,"History"))
        s=self.i.History(self.path)
        a="保留文本"+"多行内容"*30
        s.accept(1,self.rows(a),"base")
        s.accept(2,self.rows("二群专用"),"base")
        self.assertEqual(len(list(self.path.glob("*.sqlite3"))),2)
        s=self.i.History(self.path)
        self.assertIn(a,s.views()[0])
        self.assertNotIn("二群专用",s.views()[0])
        self.assertNotIn(a,s.views()[1])
        self.assertIn("二群专用",s.views()[1])
        for path in self.path.glob("*"):
            self.assertNotIn("二群专用".encode(),path.read_bytes())
            self.assertNotIn(a.encode(),path.read_bytes())

    def test_whitelist_and_duplicate_labels(self):
        self.assertTrue(hasattr(self.i,"choose"))
        self.assertEqual(self.i.choose(1,[(2,57),(2,92)]),0)
        self.assertEqual(self.i.choose(2,[(2,200)]),0)
        self.assertEqual(self.i.choose(1,[(2,153)]),153)
        self.assertEqual(self.i.choose(1,[(2,39)]),0)
        self.assertEqual(self.i.choose(0,[(2,140)]),0)


if __name__=="__main__":
    unittest.main()
