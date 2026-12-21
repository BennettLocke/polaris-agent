"""No real chat or credentials. Includes privacy boundary and quantity tests."""
import sys,unittest,tempfile,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import probes

class Monitor(unittest.TestCase):
    def test_switch_cannot_call_the_new_color_previous_one(self):
        from rehearsal import Session
        from test_rehearsal import Fake,question
        from unittest.mock import patch
        entry={'key':'a'*32}
        link=Fake()
        out=dict(link.draft(sku='SJ0012'),stock='zero',draft='您好，上一款暂时没有可用库存，需要帮您核实一下补货吗？')
        with patch.object(link,'draft',return_value=out):
            Session(link).work(entry,[question('SJ0011还有现货吗'),question('那红色呢？')],'mention')
        self.assertNotIn('上一款',entry['card']['draft'])
        self.assertIn('没有可用库存',entry['card']['draft'])
        self.assertEqual(entry['result'][1]['pSource'],2)

    def test_new_uncertain_mention_must_not_reuse_previous_trigger(self):
        from advice import advance,REVIEW
        from test_advice import msg
        first=advance(None,[msg('@北极星 请核对')],10,5)
        self.assertEqual(advance(first,[msg('@北极星那红色呢？')],12,5)['code'],REVIEW)

    def test_ambiguous_quantity_does_not_inherit_a_number(self):
        from rehearsal import plan,Catalog
        from test_rehearsal import question,ITEMS
        for t in ('1.5套','0套','10到20套','10件或20套','1,500套','大约30套','3箱每箱20套'):
            self.assertIsNone(plan([question('SJ0011有货吗'),question(t)],Catalog(ITEMS)),t)
    def test_only_stock_summary_can_have_integer_quantities(self):
        from preview_link import execute
        from unittest.mock import Mock
        link=Mock()
        args=dict(job='a'*32,trigger='mention',sku='SJ0011',context='current',intent='stock',qty=25,unit='套')
        execute(link,dict(op='draft',args=args))
        link.draft.assert_called_once_with(**args)
        for changes in (dict(unit='车'),dict(qty=True),dict(qty='5'),dict(intent='hello'),dict(extra='原文')):
            with self.assertRaises(ValueError):execute(link,dict(op='draft',args=dict(args,**changes)))
    def test_wrong_erp_product_never_published(self):
        from rehearsal import Session
        from test_rehearsal import Fake,question
        from unittest.mock import patch
        entry={'key':'a'*32}
        link=Fake()
        wrong=link.draft()
        with patch.object(link,'draft',return_value=wrong):
            Session(link).work(entry,[question('SJ0012有货吗')],'mention')
        self.assertNotIn('card',entry)
        self.assertEqual(entry['result'][1]['pState'],3)
    def test_private_fields_cannot_enter_the_monitor(self):
        doc=dict(state='running',mode='idle',loops=5,sec=3,notes='secret',events=[
            dict(g=1,s='append',t=2,local='secret',v=dict(pState=2,judge1=2,name='secret',preview='secret')),
            dict(g=5,s='secret',t=3,v=dict(pState='secret',total5=100))])
        data=probes.summary(doc,4)
        self.assertNotIn('secret',json.dumps(data))
        self.assertEqual(data['events'][0]['pState'],2)
        self.assertEqual(data['events'][0]['judge'],2)
        self.assertEqual(len(data['events']),1)
        self.assertFalse(data['alerts'])
        self.assertIn('stale',probes.summary(doc,65)['alerts'])
    def test_warning_and_gate(self):
        for mode,code in [('locked','locked'),('title','title'),('window','window'),('storage','storage')]:
            self.assertIn(code,probes.summary(dict(state='running',mode=mode),2)['alerts'])
        for state in ['blocked','expired','closed','paused']:
            self.assertFalse(probes.summary(dict(state=state),1)['live'])
        self.assertIn('preview',probes.summary(dict(state='running',mode='idle',events=[
            dict(g=1,s='idle',v=dict(pState=3))]),0)['alerts'])
    def test_reload_works_only_with_a_current_live_observer(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            for state in ['paused','closed','blocked','running']:
                (path/'summary.json').write_text(json.dumps(dict(state=state,mode='idle',allowReload=1)))
                self.assertEqual(bool(probes.request(path)),state=='running')
            self.assertRegex((path/'reload.txt').read_text(),r'^[0-9a-f]{32}$')
    def test_do_not_share_expired_or_other_groups(self):
        rows=[dict(group=g,sku='SJ0012',draft='请问需要多少套？',until=int(time.time())+100,name='secret') for g in (1,4)]
        rows.append(dict(rows[0],group=2,until=0))
        valid=probes.suggestions(rows)
        self.assertEqual([e['group'] for e in valid],[1])
        self.assertNotIn('secret',json.dumps(valid))

if __name__=='__main__':unittest.main()
