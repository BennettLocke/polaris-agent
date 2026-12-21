import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import bench151 as b


class Bench(unittest.TestCase):
    def test_suite_size_and_fixed_oracles(self):
        rules = b.rules()
        self.assertEqual(len({r['id'] for r in rules}),300)
        self.assertEqual(len([r for r in rules if r['tag']=='换规格']),20)
        self.assertTrue(all(x['passed'] for x in rules))
        self.assertEqual(sum(len(b.frame_cases(i)) for i in range(40)),200)
        self.assertTrue(all(b.continuity().values()))

    def test_bounded_commands(self):
        for args in ([],['sample','8'],['sample','-1'],['ocr','01'],['sample','0','extra'],
                     ['reload'],['draft'],['send'],['health','name']):
            with self.assertRaises(ValueError):
                b.run(args)

    def test_health_cannot_disclose_chat(self):
        with patch.object(b.probes,'read',return_value={'events':[dict(
                t=23,g=1,total=9,holes=0,judge=2,pState=1,other='private')]}):
            self.assertNotIn('private',str(b.health()))

    def test_disabled_blocks_remote(self):
        for flag in ('live','worker','trial','alerts'):
            state = dict(live=True,worker=1,trial=1,alerts=[])
            state[flag] = ['locked'] if flag=='alerts' else 0
            with patch.object(b,'health',return_value=state):
                self.assertEqual(b.run(['sample','0'])['skipped'],'observer')

    def test_sample_plan_is_checked_before_request(self):
        from https_preview import Gateway
        from time import time
        state = dict(live=True,worker=1,trial=1,alerts=[])
        class Fake:
            def catalog(self):
                return b.CATALOG
            def draft(self,**k):
                self.test = k
                return dict(product=k['sku'],stock='short',source='guard',checked=time(),
                            draft='目前可用库存不足，需要我帮您核实补货情况吗？')
        fake = Fake()
        with patch.object(b,'health',return_value=state),patch('https_preview.Gateway',return_value=fake):
            result = b.probe(1)
            self.assertTrue(result['passed'])
            self.assertEqual(result['source'],'guard')
            self.assertEqual(set(fake.test),{'job','trigger','intent','sku','context','qty','unit'})
            self.assertEqual(fake.test['qty'],300)
            del fake.test
            with patch.object(fake,'catalog',return_value=[]):
                self.assertFalse(b.probe(0)['passed'])
                self.assertFalse(hasattr(fake,'test'))

    def test_grading(self):
        self.assertEqual(b.distance(b.norm('ＳＪ １１１１？'),b.norm('SJ1111?')),0)
        self.assertEqual(b.distance('商品蓝色','商品红色'),1)
        self.assertEqual(b.distance('漏读',''),2)
        self.assertFalse(b.consistent('available','暂时没有可用库存，需要核实补货吗？'))
        self.assertFalse(b.consistent('zero','暂时没有可用库存，保证可以发货。'))
        self.assertTrue(b.consistent('zero','暂时没有可用库存，您需要核实补货吗？'))


if __name__=='__main__':
    unittest.main()
