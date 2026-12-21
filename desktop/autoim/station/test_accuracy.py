"""Deterministic boundaries, code cross-checks and follow-up questions."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
from autoim.wecom.visual_ocr import TextSpan
from integrated import w,content
from advice import advance,REVIEW
from rehearsal import Catalog,plan
from test_rehearsal import question,ITEMS

class ProductFollowUp(unittest.TestCase):
    def setUp(self):
        self.cat=Catalog(ITEMS)
    def ask(self,*texts):
        return plan([question(t) for t in texts],self.cat)
    def test_stock_color_change_uses_new_variant(self):
        data=self.ask('@北极星 请问模拟半斤黄色还有现货吗？','@北极星 那红色呢？')
        self.assertEqual(data,dict(intent='stock',sku='SJ0012',context='previous'))
    def test_visible_at_gap_with_followup(self):
        from advice import mention
        from test_advice import msg
        self.assertEqual(mention(msg('@北极星那红色呢？',method='AT_GAP').message),2)
        self.assertEqual(mention(msg('@北极星那红色呢？').message),0)
        self.assertEqual(mention(msg('@北极星员工',method='AT_GAP').message),0)
    def test_code_followup_inherits_stock_not_old_code(self):
        self.assertEqual(self.ask('SJ0011库存呢？','@北极星 SJ0012呢？')['intent'],'stock')
        self.assertEqual(self.ask('SJ0011库存呢？','@北极星 SJ0012呢？')['sku'],'SJ0012')
        self.assertEqual(self.ask('SJ0011库存呢？','@北极星 SJ0012的材质？')['intent'],'product')
    def test_color_before_question_and_pronoun(self):
        self.assertEqual(self.ask('看下模拟半斤','红色','@北极星 这款还有库存吗？')['sku'],'SJ0012')
        self.assertEqual(self.ask('SJ0011还有现货吗','@北极星 那这个呢？')['intent'],'stock')
    def test_no_color_inference_across_people_or_conflicting_variants(self):
        for item in [question('红色呢？','乙'),dict(question('红色呢？'),sender_suffix='')]:
            self.assertFalse(plan([question('SJ0011还有吗？'),item],self.cat)['sku'])
        self.assertFalse(self.ask('SJ0011还有吗？','另一款红色呢？')['sku'])
        self.assertFalse(self.ask('SJ0011还有吗？','那紫色呢？')['sku'])
        self.assertFalse(self.ask('SJ0011还有吗？','红色和黄色呢？')['sku'])
        multiple=Catalog(ITEMS+[['SJ0023','【模拟】半斤','红色']])
        self.assertFalse(plan([question('SJ0011库存？'),question('红色呢？')],multiple)['sku'])
    def test_bad_sku_blocks_title_and_stale_context(self):
        for token in ('SI0011','SJ00I1','5J0011','SJ0011 SJ0012','SJ0011-2','SJ0011A'):
            with self.subTest(token=token):
                self.assertFalse(self.ask(token+' 模拟半斤黄色还有吗？')['sku'])
        self.assertFalse(self.ask('SJ0011库存？','SI0012','这款还有吗？')['sku'])
        self.assertFalse(self.ask('SJ0011库存？','另一个款式','这款还有吗？')['sku'])
    def test_no_draft_if_fragment_or_code_uncertain(self):
        for state in ('OCR_PARTIAL','SKU_UNCERTAIN'):
            self.assertIsNone(plan([dict(question('@北极星 SJ0011现货吗'),status=state)],self.cat))
            self.assertFalse(self.ask('SJ0011库存？','这款尺寸多少？')['intent']=='stock')

class Evidence(unittest.TestCase):
    def test_rechecking_different_code_hides_a_cached_suggestion(self):
        from types import SimpleNamespace as NS
        from rehearsal import Session,GROUPS
        trial=Session(None)
        entry={'key':'old'}
        trial.jobs[1]=entry
        history=NS(registry=NS(names=GROUPS,enabled=(1,)))
        text,stats=trial.step(history,1,dict(judge1=2,tailHold=2),'same')
        self.assertIn('款号',text)
        self.assertFalse(stats.get('pReady'))
        self.assertTrue(entry.get('cancel'))
    def test_review_explains_the_specific_missing_proof(self):
        from types import SimpleNamespace as NS
        from rehearsal import Session,GROUPS
        trial=Session(None)
        h=NS(registry=NS(names=GROUPS,enabled=(1,)))
        for number,why in [(3,'提及'),(4,'昵称'),(5,'衔接')]:
            t,n=trial.step(h,1,dict(judge1=5,reviewWhy=number),'idle')
            self.assertIn(why,t)
            self.assertFalse(n.get('pReady'))
    def test_highlight_change_on_followup_is_one_fresh_question(self):
        import tempfile
        from integrated import History
        from test_continuity import rows,SIZE
        from rehearsal import context_rows
        with tempfile.TemporaryDirectory() as path:
            h=History(Path(path))
            page=rows('历史1','历史2','历史3')
            h.accept(1,page,'base',SIZE)
            def arrive(t):
                prev=page[-1].message.box.top
                page.extend(rows(t,top=prev+72))
                page[-1].message.method='AT_GAP'
                return h.accept(1,page,'append',SIZE)
            self.assertEqual(arrive('@北极星 请问模拟半斤黄色还有现货吗？')['fresh'],1)
            page[-1].message.text='@北极星请问模拟半斤黄色还有现货吗？'
            result=arrive('@北极星 那红色呢？')
            self.assertEqual((result['fresh'],result['lost'],result['atHits1']),(1,0,2))
            self.assertEqual(plan(context_rows(h.stores[0],1),Catalog(ITEMS))['sku'],'SJ0012')

class TailReview(unittest.TestCase):
    def setUp(self):
        import tempfile
        from integrated import History
        from test_continuity import rows,SIZE
        from test_advice import msg
        from test_rehearsal import Fake
        from rehearsal import Session
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.h=History(self.path)
        self.gateway=Fake()
        self.session=Session(self.gateway)
        self.page=rows('较早的旧文字','历史甲','历史乙','历史丙','历史丁','@北极星请问模拟半斤黄色还有现货吗？')
        self.h.accept(1,self.page,'base',SIZE)
        def add(text):
            row=msg(text,method='AT_GAP')
            row.suffix='微信'
            row.message.box=rows('x',top=95+len(self.page)*72)[0].message.box
            self.page.append(row)
        add('@北极星请问模拟半斤黄色还有现货吗？')
        self.assertEqual(self.h.accept(1,self.page,'append',SIZE)['judge1'],2)
        self.page[0].message.text='旧文字有一处差异'
        add('@北极星那红色呢？')
        self.v=self.h.accept(1,self.page,'gap',SIZE)
        self.assertEqual((self.v['lost'],self.v['judge1']),(1,5))
        self.ledger=self.h.stores[0]

    def step(self):
        import time
        for _ in range(50):
            answer,stats=self.session.step(self.h,1,dict(self.v),'same',self.page)
            if stats['pState']!=1:return answer,stats
            time.sleep(.01)
        self.fail('timeout')

    def test_only_preview_the_verified_pair_after_restart(self):
        from integrated import History
        from test_continuity import SIZE
        self.h=History(self.path)
        self.v=self.h.accept(1,self.page,'base',SIZE)
        text,v=self.step()
        self.assertEqual((v['pReady'],v['pContext'],v['pPair']),(1,1,1))
        self.assertIn('结合上文',text)
        self.step()
        self.assertEqual(len(self.gateway.calls),1)
        self.assertEqual(self.gateway.calls[0]['sku'],'SJ0012')
        self.assertEqual(set(self.gateway.calls[0]),{'intent','sku','context','trigger','job'})
        self.assertEqual((self.v['holes1'],self.v['fresh'],self.v['judge1']),(1,0,5))

    def test_cannot_override_an_intervening_person_or_weak_actor(self):
        from copy import deepcopy
        for key,value in (('name','他人'),('sender_suffix',''),('sender_score',.78),
                          ('direction','OUTBOUND'),('status','OCR_PARTIAL'),('method','OCR'),
                          ('text','@北极星 SJ0012价格呢？')):
            events=deepcopy(self.ledger.events)
            self.ledger.events[-1]['content'][-1][key]=value
            self.assertFalse(self.step()[1].get('pReady'))
            self.ledger.events=events
        self.ledger.staff=('测试客户@微信',)
        self.assertFalse(self.step()[1].get('pReady'))
        self.assertFalse(self.gateway.calls)

    def test_original_event_must_be_recent_and_unchanged(self):
        from copy import deepcopy
        old=self.ledger.events[-2]
        saved=deepcopy(old)
        for change in ('time','state','content'):
            if change=='time':old['time']-=301
            if change=='state':old['state']='base'
            if change=='content':old['content'][-1]['text']='@北极星 SJ0012还有现货吗'
            self.assertFalse(self.step()[1].get('pReady'))
            old.update(deepcopy(saved))
        self.ledger.data['groups']['1']['bridge'].pop()
        self.assertFalse(self.step()[1].get('pReady'))
        self.assertFalse(self.gateway.calls)

    def test_changed_visible_tail_invalidates_result(self):
        self.assertTrue(self.step()[1].get('pReady'))
        self.page[-1].message.direction='OUTBOUND'
        self.assertFalse(self.step()[1].get('pReady'))
        self.assertFalse(self.session.jobs)

    def test_no_guess_when_color_is_ambiguous(self):
        self.gateway.catalog=lambda:ITEMS+[['SJ0023','【模拟】半斤','红色']]
        self.assertFalse(self.step()[1].get('pReady'))
        self.assertFalse(self.gateway.calls)

    def test_unrelated_earlier_label_mismatch_does_not_change_pair(self):
        ctx=self.ledger.data['groups']['1']
        ctx['bridge'][0][1]=self.ledger.tag(1,'name','较早记录的另一个昵称')
        self.assertTrue(self.step()[1].get('pPair'))
        self.assertEqual(self.gateway.calls[0]['sku'],'SJ0012')

    def test_no_pair_with_too_few_nearby_matches_or_changed_origin(self):
        ctx=self.ledger.data['groups']['1']
        last=ctx['bridge'][-1][1]
        ctx['bridge'][-1][1]=self.ledger.tag(1,'name','换人')
        self.assertFalse(self.step()[1].get('pReady'))
        ctx['bridge'][-1][1]=last
        for i in (-3,-4,-5):
            ctx['bridge'][i][0]=self.ledger.tag(1,'changed',i)
        self.assertFalse(self.step()[1].get('pReady'))
        self.assertFalse(self.gateway.calls)

class Screen(unittest.TestCase):
    def make(self,first,other,blue=True):
        px=np.full((200,500,3),(250,247,245),np.uint8)
        px[62:97,16:326]=(235,231,228)
        if blue:px[68:90,26:96]=(232,213,198)
        # Simulated ink run on each side of the visible separation.
        px[73:85,29:91:3]=0
        px[73:85,100:314:3]=0
        class Reader:
            def read(self,px,box,single_line=False):
                if not single_line:return (TextSpan(first,w.Box(28,71,315,88),.98),)
                text='@北极星' if box.width<90 else other
                return (TextSpan(text,box,.98),) if text else ()
        items,_,_,diag=w.read_chat(px,Reader(),w.Box(0,0,500,200))
        self.assertEqual(len(items),1)
        return items[0],diag
    def test_nested_tag_never_shrinks_the_whole_bubble(self):
        t='@北极星 请问模拟半斤黄色还有现货吗？'
        row,d=self.make(t,t)
        self.assertEqual(w.clean(row.message.text),w.clean(t))
        self.assertGreater(row.message.box.width,280)
        self.assertEqual(d.get('atExpanded'),1)
    def test_reread_incomplete_body(self):
        row,d=self.make('@北极星','@北极星 请问模拟半斤黄色还有现货吗？')
        self.assertIn('黄色',row.message.text)
        self.assertGreater(d.get('bodyRetry',0),0)
    def test_conflicting_valid_codes_hold(self):
        row,d=self.make('@北极星 SJ0011还有吗','@北极星 SJ0012还有吗',False)
        self.assertEqual(row.message.status,'SKU_UNCERTAIN')
        self.assertEqual(advance({},[row],123,5)['code'],REVIEW)
        self.assertIsNone(plan([content(row)],Catalog(ITEMS)))
    def test_hidden_body_never_becomes_just_a_mention(self):
        row,_=self.make('@北极星','@北极星')
        self.assertEqual(row.message.status,'OCR_PARTIAL')
        self.assertEqual(advance({},[row],123,5)['code'],REVIEW)
    def test_exact_sku_secondary_read(self):
        row,d=self.make('@北极星 SJ0011还有吗','@北极星 SJ0011还有吗',False)
        self.assertEqual(d.get('skuChecked'),1)
        self.assertEqual(plan([content(row)],Catalog(ITEMS))['sku'],'SJ0011')

if __name__=='__main__':unittest.main()
