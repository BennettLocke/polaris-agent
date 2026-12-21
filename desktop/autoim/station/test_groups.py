"""Group boundaries and read-only access with isolated, fictitious archives."""
import os
import tempfile
import unittest
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent))
import integrated as i
import adaptive
from test_continuity import rows,SIZE
from test_adaptive import fake,encode
import io
import numpy as np
w=i.w

class GroupTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.names=list(w.GROUPS)+["北极星测试群3"]
    def registry(self,enabled=(1,2,3)):
        return i.Registry(self.names,enabled)

    def test_disabled_ambiguous_and_unapproved(self):
        r=self.registry((1,3))
        self.assertEqual(r.find(self.names[2],.99),3)
        for s in (self.names[1],self.names[2]+"1","北极星测试群...","无关会话",self.names[0]+"外部"):
            self.assertEqual(r.find(s,.99),0)
        self.assertEqual(r.find(self.names[0],.2),0)
        for bad in ("",self.names[1],"北极星测试群２","北极星测…","含\n控制字符"):
            with self.assertRaises(ValueError):i.Registry(self.names+[bad],(1,2))
        with self.assertRaises(ValueError):i.Registry(self.names[::-1],(1,2))
        with self.assertRaises(ValueError):i.Registry(self.names,(0,3))
        self.assertEqual(r.target(1,[(2,121),(3,205)]),(3,205))
        self.assertEqual(r.target(1,[(3,205),(3,288)]),(0,0))
        self.assertEqual(r.target(2,[(1,150)]),(0,0))
        self.assertEqual(self.registry().target(2,[(1,123),(3,345)]),(3,345))
        self.assertEqual(self.registry().target(3,[(1,123),(2,345)]),(1,123))

    def test_protected_registry(self):
        p=self.root/"groups.dat"
        p.write_bytes(i.freeze(dict(names=self.names,enabled=[1,3])))
        r=i.Registry.load(self.root)
        self.assertEqual(r.find(self.names[1],.99),0)
        self.assertEqual(r.find(self.names[2],.99),3)
        self.assertNotIn(self.names[2].encode(),p.read_bytes())
        p.write_bytes(b"broken")
        with self.assertRaises(Exception):i.Registry.load(self.root)

    def test_disabled_body_never_read(self):
        class Reader:
            def read(inner,px,box,**kw):
                self.assertLess(box.top,40)
                return (NS(text=w.GROUPS[1],score=.99),)
        obs=adaptive.Adaptive(Reader(),self.registry((1,3)))
        frame=adaptive.receive(io.BytesIO(encode(fake(1080,760),96)))
        self.assertEqual(obs.sample(frame)["state"],"sizing")
        self.assertEqual(obs.sample(frame)["state"],"title")

    def test_archive_search_isolated_and_paginated(self):
        r=self.registry()
        h=i.History(self.root,r)
        for g in (1,2,3):h.accept(g,rows("同文",sender="乙"),"base",SIZE)
        for n in range(1,16):
            h.accept(3,rows("同文",*[str(k)+"明细" for k in range(1,n+1)],sender="乙"),"append",SIZE)
        self.assertEqual(h.counters()["total3"],15)
        self.assertEqual(h.counters()["total1"],0)
        for g in (1,2):self.assertNotIn("明细",i.archive(self.root,r,g,"",0)["text"])
        page=i.archive(self.root,r,3,"乙",0)
        self.assertTrue(page["more"])
        self.assertIn("15明细",page["text"])
        self.assertNotIn("15明细",i.archive(self.root,r,3,"乙",1)["text"])
        self.assertIn("15明细",i.archive(self.root,r,3,"15明细",0)["text"])
        self.assertNotIn("同文",i.archive(self.root,r,3,"15明细",0)["text"])
        self.assertNotIn("明细",i.archive(self.root,r,3,"另一人",0)["text"])
        with self.assertRaises(ValueError):i.archive(self.root,r,4,"",0)
        self.assertEqual(len(list(self.root.glob("*.sqlite3"))),3)
        self.assertFalse(any("明细".encode() in f.read_bytes() for f in self.root.glob("*.sqlite3")))
        h=i.History(self.root,self.registry((1,2)))
        with self.assertRaises(ValueError):h.accept(3,rows("暂停期间"),"base",SIZE)
        self.assertIn("15明细",i.archive(self.root,r,3,"",0)["text"])
        self.assertNotIn("暂停期间",i.archive(self.root,r,3,"",0)["text"])
        # A replacement list must never inherit a different group's file at slot 3.
        other=i.Registry(self.names[:2]+["另一个测试群"],[1,3])
        self.assertNotIn("明细",i.archive(self.root,other,3,"",0)["text"])

    def test_expired_archive_readonly(self):
        r=self.registry()
        self.assertFalse(i.archive(self.root,r,2,"",0)["text"])
        self.assertFalse(list(self.root.glob("*.sqlite3")))
        s=i.Ledger(r.path(self.root,1))
        s.accept(1,rows("已经过期"),"base",now=int(time.time())-8*86400)
        self.assertNotIn("已经过期",i.archive(self.root,r,1,"",0)["text"])

    def test_no_false_gap_on_upgrade(self):
        h=i.History(self.root)
        a=rows("甲","乙","丙",sender="")
        h.accept(1,a,"base",SIZE,marks=["abc","def","ghi"])
        h=i.History(self.root)
        b=rows("甲","乙","丙",sender="清晰昵称")
        r=h.accept(1,b,"base",SIZE,marks=["abc","def","ghi"])
        self.assertEqual((r["restored"],r["holes1"],r["total1"]),(1,0,0))

    def test_disabled_archive_expires_without_reopening_chat(self):
        import sqlite3
        from contextlib import closing
        r=self.registry((1,2))
        s=i.Ledger(r.path(self.root,3))
        s.accept(3,rows("过期"),"base",now=int(time.time())-9*86400)
        i.History(self.root,r)
        with closing(sqlite3.connect(s.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM history").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM checkpoint").fetchone()[0],0)

    def test_sender_strip_and_no_inheritance(self):
        from dataclasses import replace
        from adaptive import attach_senders
        class O:
            def read(inner,px,b,**kw):
                return (NS(text="甲（测验）@微信",score=.97),)
        a=rows("甲","乙","丙",top=135,sender="")
        a[2].message.direction="OUTBOUND"
        px=np.full((500,900,3),(250,247,245),dtype=np.uint8)
        px[114:126,326:408:2]=(135,112,90)
        items=attach_senders(px,w.Box(310,81,891,496),a,O())
        self.assertEqual([q.message.sender_name for q in items],["甲(测验)","",""])
        self.assertEqual([i.content(q)["sender_source"] for q in items],["label","unknown","self"])
        self.assertFalse(any(i.content(q)["sender_verified"] for q in items))
        self.assertEqual(i.content(items[0])["sender_suffix"],"微信")
        self.assertNotIn("@微信",i.content(items[0])["name"])

    def test_third_scroll_packet(self):
        img=encode(fake(1080,760),96)
        self.assertEqual(adaptive.receive(io.BytesIO(b"WCD3"+img[4:])).scan,3)
        with self.assertRaises(ValueError):adaptive.receive(io.BytesIO(b"WCD0"+img[4:]))

if __name__=="__main__":unittest.main()
