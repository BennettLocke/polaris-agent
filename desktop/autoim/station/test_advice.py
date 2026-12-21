"""Read-only WeCom judgment. Run with synthetic rows and a temporary Windows profile store."""
import tempfile,time,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_continuity import rows,SIZE
from integrated import Registry,Ledger,History
import watch as w


def msg(text,side="INBOUND",who="测试客户",kind="TEXT",method="OCR"):
    x=rows(text,sender=who)[0]
    x.message.direction=side
    x.message.kind=kind
    x.message.method=method
    x.source="label"
    x.score=.99
    return x


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.r=Registry(list(w.GROUPS)+["北极星测试群3"],[1,2,3])
    def test_badge_out_of_turn_and_safety(self):
        r=self.r
        self.assertEqual(r.target(1,[(2,180),(3,215)],(3,)),(3,215))
        self.assertEqual(r.target(1,[(2,180),(3,215),(3,275)],(3,)),(2,180))
        self.assertEqual(r.target(1,[(2,180)],(3,)),(2,180))
        self.assertEqual(r.target(1,[(2,180),(3,215)],()),(2,180))
        self.assertEqual(r.target(0,[(2,180)],(2,)),(0,0))
        r=Registry(self.r.names,[1,3])
        self.assertEqual(r.target(1,[(2,180),(3,215)],(2,)),(3,215))

    def test_bright_image_under_compact_header(self):
        from test_adaptive import fake
        import adaptive
        p=fake(1280,1400,group=2,top=63)
        p[64:686,326:893]=(62,174,254)
        g,mask=adaptive.locate(p)
        self.assertEqual(mask,15)
        self.assertEqual(g.chat.top,65)
        p[63,310:]=(250,247,245)
        self.assertIsNone(adaptive.locate(p)[0])

    def test_recurring_badge_cannot_starve_other_group(self):
        active=1
        seen=[]
        for _ in range(9):
            candidates=[(n,n*100) for n in [1,2,3] if n!=active]
            active,_=self.r.target(active,candidates,(1,3))
            seen.append(active)
        self.assertIn(2,seen[:4])
        self.assertIn(2,seen[4:])


class ReadOnly(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"one.sqlite3"
        self.book=Ledger(self.path)
        self.book.minutes=1
        self.visible=rows("昨天","今天")
        self.t=int(time.time())
        self.show(0,"base")

    def show(self,t,state="same",*items):
        for x in items:
            x.message.box=w.Box(326,95+len(self.visible)*72,495,131+len(self.visible)*72)
            self.visible.append(x)
        self.book.accept(1,self.visible,state,now=self.t+t,layout=SIZE)
        return self.book.data["groups"]["1"].get("advice",{})

    def test_timer_pinned_to_first_new_question(self):
        v=self.show(1,"append",msg("请问还有库存吗？"))
        self.assertEqual(v.get("code"),1)
        self.assertEqual(v["deadline"],self.t+61)
        self.assertEqual(self.show(42,"append",msg("还有红色的吗？"))["deadline"],self.t+61)
        self.assertEqual(self.show(60,"idle")["code"],1)
        self.assertEqual(self.show(61,"idle")["code"],3)
        self.assertEqual(self.show(90,"same")["timeouts"],1)
        self.assertEqual(self.show(93,"append",msg("已安排","OUTBOUND"))["code"],4)
        self.assertEqual(self.show(181,"idle")["code"],4)

    def test_right_side_before_expiry_and_later_question(self):
        self.show(1,"append",msg("能否帮忙看看？"))
        v=self.show(61,"append",msg("我处理了","OUTBOUND"))
        self.assertEqual((v.get("code"),v.get("timeouts"),v.get("human")),(4,0,1))
        self.assertEqual(self.show(99,"append",msg("怎么走？"))["deadline"],self.t+159)

    def test_mention_order_and_separator(self):
        q=msg("@北极星 请核对")
        v=self.show(1,"append",q)
        self.assertEqual((v.get("code"),v.get("mentions")),(2,1))
        self.assertEqual(self.show(2,"append",msg("收到","OUTBOUND"),msg("＠北极星，麻烦看看"))["code"],2)
        self.assertEqual(self.show(3,"append",msg("@北极星请核对",method="AT_GAP"),msg("收到","OUTBOUND"))["code"],4)
        self.assertEqual(self.show(99,"same")["mentions"],3)

    def test_no_triggers_on_unverified_material(self):
        for x in [msg("谢谢"),msg("@北极星辰 在吗？"),msg("abc@北极星"),msg("其他@北极星"),
                  msg("引用 @北极星 测试",kind="COMPLEX_CANDIDATE"),msg("@其他人 有库存吗？"),
                  msg("「@北极星 请核对」"),msg("@北极星",kind="IMAGE")]:
            self.assertNotIn(self.show(1,"append",x).get("code",0),(1,2,3))
        self.assertEqual(self.show(2,"append",msg("请问退款怎么办？")).get("code"),7)
        self.assertNotEqual(self.show(200,"idle")["code"],3)

    def test_uncertainty_blocks_old_advice(self):
        self.show(1,"append",msg("有货吗"))
        self.visible=rows("不连续","@北极星 请核对")
        self.assertEqual(self.show(20,"gap").get("code"),5)
        self.assertNotEqual(self.show(99,"idle")["code"],3)

    def test_state_sealed_restart_and_no_history_trigger(self):
        self.show(1,"append",msg("有货吗？"))
        self.book=Ledger(self.path)
        self.assertEqual(self.show(10,"base").get("deadline"),self.t+61)
        self.assertEqual(self.show(62,"idle")["timeouts"],1)
        self.book=Ledger(self.path)
        x=self.show(65,"base",msg("@北极星 请核对"))
        self.assertEqual(x["code"],5)
        self.assertEqual(x["mentions"],0)
        self.assertNotIn("有货吗".encode(),self.path.read_bytes())
        self.assertNotIn(b"deadline",self.path.read_bytes())

    def test_per_room_employee_only_exact_label(self):
        self.book.staff=("店员甲",)
        self.show(1,"append",msg("请问还有库存吗？"))
        self.assertEqual(self.show(2,"append",msg("收到",who="店员甲乙")).get("code"),1)
        self.assertEqual(self.show(3,"append",msg("刚看到",who="店员甲")).get("code"),4)
        self.assertEqual(self.show(6,"append",msg("怎么下单？")).get("code"),1)
        x=msg("已处理",who="店员甲")
        x.suffix="微信"
        self.assertEqual(self.show(9,"append",x)["code"],1)
        x=msg("已处理",who="店员甲")
        x.score=.65
        self.assertEqual(self.show(10,"append",x)["code"],5)

    def test_recovered_nickname_on_stationary_screen(self):
        from continuity import link
        before=[[str(n),"sender"] for n in range(6)]
        now=[item[:] for item in before]
        before[4][1]=""
        positions=[[100+80*n,36,326] for n in range(6)]
        prev=dict(ids=before,positions=positions,marks=list("ABCDEF"))
        self.assertEqual(link(prev,now,positions,list("ABCDzF"),"base",restored=True).count,6)
        before[4][1]="other"
        self.assertEqual(link(prev,now,positions,list("ABCDzF"),"base",restored=True).count,0)
        before[4][1]=""
        now[4][0]="another message"
        self.assertEqual(link(prev,now,positions,list("ABCDzF"),"base",restored=True).count,0)

    def test_stationary_resume_keeps_one_mention_until_actual_reply(self):
        h=History(self.root)
        page=rows("昨天","第一条","第二条","第三条")
        page[2].message.sender_name=""
        h.accept(1,page,"base",SIZE,list("ABCD"))
        page+=rows("@北极星 请核对",top=95+4*72)
        v=h.accept(1,page,"append",SIZE,list("ABCDE"))
        self.assertEqual((v["judge1"],v["atHits1"]),(2,1))
        h=History(self.root)
        page[2].message.sender_name="测试昵称"
        self.assertTrue(h.observe(1,page,"base",SIZE,list("ABzDE"),True)["checking"])
        v=h.observe(1,page,"same",SIZE,list("ABzDE"),True)
        self.assertEqual((v["lost"],v["fresh"],v["judge1"],v["atHits1"]),(0,0,2,1))
        page+=rows("已处理",top=95+5*72)
        page[-1].message.direction="OUTBOUND"
        v=h.accept(1,page,"append",SIZE,list("ABzDEF"))
        self.assertEqual((v["judge1"],v["rightHits1"],v["atHits1"]),(4,1,1))

    def handled_page(self):
        page=rows("昨天","今天","之前的消息","第一位客户")
        page+=rows("@北极星 请核对一下","@北极星 请核对一下",top=383,sender="")
        self.book.accept(1,page,"append",layout=SIZE,marks=list("ABCDEE"))
        page+=rows("人工接手了",top=527,sender="")
        page[-1].message.direction="OUTBOUND"
        self.book.accept(1,page,"append",layout=SIZE,marks=list("ABCDEEF"))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],4)
        for r in page[-3:-1]:
            r.message.sender_name="已可见昵称"
            r.message.text="@北极星请核对一下"
        return page

    def test_two_names_and_mention_spacing_after_switch(self):
        page=self.handled_page()
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDzzF"))
        self.assertEqual((v["lost"],v["fresh"],v["linked"]),(0,0,7))
        a=self.book.data["groups"]["1"]["advice"]
        self.assertEqual((a["code"],a["right"],a["mentions"]),(4,1,2))
        page+=rows("还有吗？",top=599)
        self.book.accept(1,page,"append",layout=SIZE,marks=list("ABCDzzFG"))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],1)

    def test_prior_gap_with_proven_outgoing_is_repaired_once(self):
        from unittest.mock import patch
        from continuity import Link
        page=self.handled_page()
        with patch("integrated.link",return_value=Link()),patch.object(
                self.book,"handled_evidence",return_value=False,create=True):
            self.assertEqual(self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDzzF"))["lost"],1)
        self.book.backfill(1,rows("上屏历史"))
        for n in range(2):
            self.book=Ledger(self.path)
            v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDzzF"))
            self.assertEqual((v["holes"],v["fixed"],v["fresh"]),(0,1,0))
            a=self.book.data["groups"]["1"]["advice"]
            self.assertEqual((a["code"],a["right"],a["mentions"]),(4,1,2))

    def test_live_switch_keeps_human_and_separate_history_gap(self):
        page=self.handled_page()
        page[-3].message.text="@北极星 请核对一下"
        page[-2].message.text="@北极星 请再次核对"
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDExF"))
        self.assertEqual((v["lost"],v["tailConfirmed"],v["fresh"]),(1,1,0))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],4)
        page[-2].message.text="另外一条"
        page[-3].message.text="改变两条"
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDyzF"))
        self.assertFalse(v.get("tailConfirmed"))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],5)

    def test_prior_text_needs_review_but_handled_tail_is_verified(self):
        from unittest.mock import patch
        from continuity import Link
        page=self.handled_page()
        # One older body has changed. Another confirmed inbound mention and
        # the final matching outbound message are still present in order.
        page[-3].message.text="@北极星 请核对一下"
        page[-2].message.text="@北极星 请再次核对"
        with patch("integrated.link",return_value=Link()),patch.object(
                self.book,"handled_evidence",return_value=0,create=True):
            self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDExF"))
        self.book=Ledger(self.path)
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABCDExF"))
        self.assertEqual((v["holes"],v["fixed"],v["fresh"]),(1,0,0))
        a=self.book.data["groups"]["1"]["advice"]
        self.assertEqual((a["code"],a["right"],a["mentions"]),(4,1,2))
        self.assertTrue(v["tailConfirmed"])
        page+=rows("还有吗？",top=599)
        self.book.accept(1,page,"append",layout=SIZE,marks=list("ABCDExFG"))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],1)

    def test_different_sender_or_last_message_stays_unverified(self):
        page=self.handled_page()
        before=self.book.data["groups"]["1"]["ids"]
        def matches():
            return self.book.handled_evidence(1,before,[self.book.signature(1,r) for r in page],page)
        self.assertTrue(matches())
        page[1].message.sender_name="其他人"
        self.assertFalse(matches())
        page[1].message.sender_name=page[0].message.sender_name
        page[-1].message.direction="INBOUND"
        self.assertFalse(matches())
        page[-1].message.direction="OUTBOUND"
        page[-1].message.text="另外的处理"
        self.assertFalse(matches())

    def test_repeated_end_does_not_prove_unrelated_history(self):
        page=self.handled_page()
        page[2].message.text="完全不同"
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABxDzzF"))
        self.assertEqual(v["lost"],1)
        self.book=Ledger(self.path)
        v=self.book.accept(1,page,"base",layout=SIZE,marks=list("ABxDzzF"))
        self.assertEqual((v["holes"],v["fixed"]),(1,0))
        self.assertEqual(self.book.data["groups"]["1"]["advice"]["code"],5)

    def test_staff_config_is_sealed_per_group(self):
        from integrated import freeze
        (self.root/"groups.dat").write_bytes(freeze(dict(names=list(w.GROUPS),enabled=[1,2],
                                                        staff=[["甲"],["乙","小张@微信"]])))
        r=Registry.load(self.root)
        self.assertEqual(tuple(r.staff[1]),("甲",))
        self.assertNotIn("甲",r.staff[2])
        h=History(self.root,r)
        for g in (1,2):
            h.accept(g,rows("昨天","今天"),"base",SIZE)
            v=h.accept(g,rows("昨天","今天")+[msg("请问还有库存吗？"),msg("处理好",who="甲")],"append",SIZE)
        self.assertEqual((v["judge1"],v["judge2"]),(4,1))

    def test_role_suffix_separator_ocr(self):
        self.book.staff=("小林(云杉·设计师·阿林)",)
        self.show(1,"append",msg("请问还有现货吗"))
        self.assertEqual(self.show(2,"append",msg("好",who="小林(云杉:设计师:阿林)"))["code"],4)
        self.show(3,"append",msg("有库存吗？"))
        self.assertEqual(self.show(4,"append",msg("好",who="小李(云杉:设计师:阿林)"))["code"],1)
        self.assertEqual(self.show(5,"append",msg("好",who="小林(云杉·设计师:阿林)"))["code"],4)
        self.book.staff=("小林·员工",)
        self.show(6,"append",msg("还有库存吗？"))
        self.assertEqual(self.show(7,"append",msg("好",who="小林:员工"))["code"],1)

    def test_group_isolation_and_lookback(self):
        h=History(self.root)
        for g in [1,2]:h.accept(g,rows("历史","@北极星 有货吗"),"base",SIZE)
        self.assertEqual(h.stores[1].backfill(2,rows("@北极星 测试")),1)
        v=h.accept(1,rows("历史","@北极星 有货吗","有货吗？"),"append",SIZE)
        self.assertEqual((v.get("judge1"),v.get("judge2")),(1,0))
        self.assertIn(v["left1"],(299,300))
        v=h.observe(1,rows("历史","@北极星 有货吗","有货吗？","@北极星 请核对"),"append",SIZE,[],True)
        self.assertEqual(v["checking"],1)
        self.assertNotIn(v["judge1"],(2,3))
        self.assertEqual(h.counters()["atHits1"],0)

if __name__=="__main__":unittest.main()
