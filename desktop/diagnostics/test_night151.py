"""A-only tests, using a private directory and no real transport or power changes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import night151 as n


def event(ts, loops, clock=None, group_time=50):
    return dict(ts=ts,live=True,worker=1,polling=1,alerts=[],loops=loops,
                sec=clock if clock is not None else ts,rss=205,groups={'1':dict(t=group_time)},
                heavy=0,failed=0,stalls=0,gaps=0,added=0,reloads=0)


class Night(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p=patch.object(n,'HOME',Path(temp.name))
        p.start()
        self.addCleanup(p.stop)

    def test_only_fixed_operations(self):
        for args in (('ocr',True),('ocr',-1),('rules',0),('reload',),('sample',8),('health & exit',)):
            with self.assertRaises(ValueError):
                n.remote(*args)

    def test_duplicate_and_incomplete_batches(self):
        data=[dict(id='V%03d'%i,passed=False) for i in range(1,26)]
        n.check_batch(data,0)
        for bad in (data[:-1],data[:24]+[data[0]],data[::-1]):
            with self.assertRaises(ValueError):
                n.check_batch(bad,0)

    def test_link_loss_and_resets(self):
        result=n.stability([event(50,100),dict(ts=80,error='lost'),event(110,125,group_time=100),
                            event(140,1,clock=2,group_time=1)])
        self.assertEqual((result['online'],result['samples'],result['issues']),(3,4,1))
        self.assertEqual(result['delta']['loops'],25)
        self.assertEqual(result['visits'],{'1':1})
        self.assertEqual(result['restarts'],1)

    def test_lock_and_scoped_stop(self):
        with n.exclusive() as acquired:
            self.assertTrue(acquired)
            self.assertFalse(n.start('night'))
        first=n.Run('night')
        first.save()
        self.assertTrue(n.stop())
        self.assertTrue(first.stopping())
        self.assertFalse(n.Run('night').stopping())

    def test_escape_simulated_reply_and_keep_fallback_distinct(self):
        job=n.Run('night')
        job.models=[dict(source='guard',passed=True,at='today',draft='<script>bad</script>')]
        job.save()
        html=(job.path/'report.html').read_text('utf8')
        self.assertNotIn('<script>',html)
        self.assertIn('复核话术',html)
        self.assertIn('来源为 MiMo<b>0',html)

    def test_offline_run_and_power_release(self):
        job=n.Run('replay')
        def stub(op,*args):
            if op=='health':
                return event(1,10)
            if op=='rules':
                return dict(rows=[dict(id='T%03d'%i,passed=True,tag='模拟') for i in range(1,301)])
            raise TimeoutError
        with patch.object(n,'remote',side_effect=stub) as call,patch.object(n,'keep_awake',return_value=True) as power:
            job.main()
        state=json.loads((job.path/'summary.json').read_text('utf8'))
        self.assertFalse(state['running'])
        self.assertEqual(len(state['errors']),8)
        self.assertEqual(state['bench']['n'],300)
        self.assertNotIn('sample',str(call.call_args_list))
        self.assertEqual([x.args[0] for x in power.call_args_list],[True,False])


if __name__=='__main__':
    unittest.main()
