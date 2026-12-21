"""Isolated preview gateway. Fixtures never reach the real ERP or model."""
import hashlib
from contextlib import closing
import os
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from console import create_app
import preview


class PreviewTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=os.path.join(tmp.name,'demo.db')
        self.c=create_app(self.db).test_client()
        self.auth={'Authorization':'Bearer '+'b'*48}
        self.station='12345678'
        config=dict(station=self.station,digest=hashlib.sha256(b'b'*48).hexdigest(),mimo='unit')
        for target, val in [('settings',config),('generate','这款目前有可用库存，请问您需要多少套？')]:
            stub=patch.object(preview,target,return_value=val)
            setattr(self,target,stub.start())
            self.addCleanup(stub.stop)
        self.req=dict(station=self.station,op='draft',job='f'*32,trigger='mention',intent='stock',sku='SJ0131',context='current')
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executescript("""
            CREATE TABLE product_sku(id integer,spu_id integer,sku_no text,color text,is_sellable integer,is_listed integer,is_stock_item integer,inventory_policy text,status text,deleted_at integer,unit_id integer);
            CREATE TABLE product_spu(id integer,title text,status text,deleted_at integer);
            CREATE TABLE inventory_balance(sku_id integer,warehouse_id integer,quantity integer,reserved_qty integer,available_qty integer,unit_id integer);
            CREATE TABLE warehouse(id integer,is_enabled integer,is_default_sales integer);
            CREATE TABLE product_unit(id integer,name text,is_enabled integer);
            INSERT INTO product_unit VALUES(1,'套',1);
            INSERT INTO product_spu VALUES(1,'模拟盒','active',NULL);
            INSERT INTO product_sku VALUES(1,1,'SJ0131','红色',1,1,1,'strict','active',NULL,1);
            INSERT INTO product_sku VALUES(2,1,'SJ0132','黄色',1,1,0,'none','active',NULL,1);
            INSERT INTO warehouse VALUES(1,1,1),(2,1,0);
            INSERT INTO inventory_balance VALUES(1,1,40,38,2,1),(1,2,99,0,99,1);
            """)
            c.execute("INSERT INTO polaris_device(station,revision,applied,minutes,paused,desktop,seen) VALUES(?,1,1,5,0,'online',?)",(self.station,int(time.time())))
        preview.reset_for_tests()

    def post(self,b,auth=None):
        return self.c.post('/api/polaris-agent/preview',json=b,headers=self.auth if auth is None else auth)

    def get_result(self,**kwargs):
        r=self.post(dict(self.req,**kwargs))
        self.assertEqual(r.status_code,200)
        for _ in range(80):
            if r.json['state']!='pending':break
            time.sleep(.01)
            r=self.post(dict(station=self.station,op='poll',job=kwargs.get('job',self.req['job'])))
        return r.json

    def test_gate(self):
        self.assertEqual(self.post(self.req,{}).status_code,401)
        self.assertEqual(self.post(dict(self.req,station='12345679')).status_code,401)
        for bad in [dict(body="聊天记录"),dict(sku="SJ0131'"),dict(context='群名'),dict(trigger='auto'),dict(intent='address')]:
            self.assertEqual(self.post(dict(self.req,**bad)).status_code,400)
        for col in ['local_pause','paused','revoked']:
            with closing(sqlite3.connect(self.db)) as c, c:c.execute('UPDATE polaris_device SET '+col+'=1')
            self.assertEqual(self.post(self.req).status_code,403)
            with closing(sqlite3.connect(self.db)) as c, c:c.execute('UPDATE polaris_device SET '+col+'=0')
        self.generate.assert_not_called()

    def test_catalog_excludes_private_sku(self):
        with closing(sqlite3.connect(self.db)) as c, c:c.execute('UPDATE product_sku SET is_listed=0 where id=2')
        r=self.post(dict(station=self.station,op='catalog'))
        self.assertEqual(r.json['items'],[['SJ0131','模拟盒','红色']])
        self.assertEqual(r.headers['Cache-Control'],'private, no-store')

    def test_model_gets_only_summary(self):
        data=self.get_result()
        self.assertEqual((data["stock"],data["source"]),('available','mimo'))
        self.assertIn("模拟盒",data["product"])
        self.assertNotIn('SJ0131',str(self.generate.call_args))
        self.assertNotIn("模拟盒",str(self.generate.call_args))
        self.get_result()
        self.generate.assert_called_once()
        self.assertEqual(self.post(dict(self.req,sku="SJ0199")).status_code,409)

    def test_qty_only_checks_matching_unit_and_available(self):
        for i,(n,unit,stock) in enumerate([(2,'套','enough'),(3,'套','short'),(1,'件','unit')]):
            result=self.get_result(job=str(i)*32,qty=n,unit=unit)
            self.assertEqual(result['stock'],stock)
            self.assertNotIn('多少套',result['draft'])
        self.assertTrue(all(len(c.args)==5 for c in self.generate.call_args_list))
        self.assertEqual([c.args[-1] for c in self.generate.call_args_list],['enough','short','unit'])

    def test_quantity_is_bounded_and_stock_only(self):
        for change in [dict(qty=1),dict(unit='套'),dict(unit='个',qty=True),
                       dict(qty='1',unit='套'),dict(unit='套',qty=0),dict(unit='套',qty=1000000),
                       dict(qty=1,unit='套',intent='hello'),dict(qty=1,unit='捆'),
                       dict(qty=1,unit='套',sku='',context='missing')]:
            self.assertEqual(self.post(dict(self.req,**change)).status_code,400)

    def test_quantity_text_cannot_contradict_result(self):
        self.assertFalse(preview.safe('库存可以满足需求。','short','stock'))
        self.assertFalse(preview.safe('可以满足，只要您今天付款。','enough','stock'))
        self.assertFalse(preview.safe('有可用库存，您需要多少套？','unit','stock'))

    def test_zero_and_no_other_warehouse_fallback(self):
        with closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE inventory_balance SET reserved_qty=40,available_qty=0 WHERE warehouse_id=1")
        res=self.get_result()
        self.assertEqual(res["stock"],'zero')
        self.assertNotIn("目前有",res['draft'])
        self.assertEqual(res["source"],'guard')

    def test_unknown_not_zero(self):
        with closing(sqlite3.connect(self.db)) as c, c:c.execute('DELETE FROM inventory_balance WHERE warehouse_id=1')
        self.assertEqual(self.get_result()['stock'],'unknown')

    def test_untracked_and_hidden(self):
        self.assertEqual(self.get_result(sku='SJ0132')['stock'],'unknown')
        with closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE product_sku SET is_listed=0")
        self.assertEqual(self.get_result(job="d"*32)['stock'],'unknown')

    def test_no_product_no_stock_claim(self):
        self.generate.return_value='请问您想了解哪款包装，方便提供款号或颜色吗？'
        r=self.get_result(sku='',context='missing')
        self.assertEqual((r['stock'],r['source']),('missing','mimo'))
        self.assertNotIn('有货',r['draft'])

    def test_model_failure_or_injection(self):
        for attack in ['保证明天发货','http://example.com','有货，底价十元。','库存一百套','请联系13888888888','已下单','暂时没有库存，您需要多少套？']:
            self.assertFalse(preview.safe(attack,'available','stock'),attack)
        self.generate.side_effect=TimeoutError
        self.assertEqual(self.get_result()['source'],'fallback')

    def test_ambiguous_default_and_stale_station(self):
        with closing(sqlite3.connect(self.db)) as c, c:c.execute('UPDATE warehouse SET is_default_sales=1')
        self.assertEqual(self.get_result()['stock'],'unknown')
        with closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE polaris_device SET seen=0")
        self.assertEqual(self.post(self.req).status_code,403)
