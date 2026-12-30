"""Exercise the receipt query against both generations of the ERP schema."""

import re
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import pymysql

import purchase


class GiftPurchase(unittest.TestCase):
    def setUp(self):
        connection = pymysql.connect(defer_connect=True)
        connection.server_status = 0
        self.mysql = connection.cursor()
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.create_function("UNIX_TIMESTAMP", 1, int)
        db.create_function("FROM_UNIXTIME", 1, int)
        # Simulate MySQL's case-insensitive default collation.
        db.create_function("REGEXP", 2, lambda pattern, value: bool(re.search(pattern, value, re.I)))
        db.executescript("""
            CREATE TABLE stock_document(id, doc_no, doc_type, direction DEFAULT 'in',
                status DEFAULT 'confirmed', confirmed_at DEFAULT 100, canceled_at, note,
                related_party_id, warehouse_id);
            CREATE TABLE stock_document_item(id, stock_document_id, quantity DEFAULT 1,
                sku_id, sku_no_snapshot, title_snapshot, unit_id);
            CREATE TABLE product_sku(id, sku_no, color, default_supplier_id, unit_id,
                status, deleted_at, purchase_policy, spu_id);
            CREATE TABLE product_spu(id, status, deleted_at, product_type, series, title,
                purchase_policy, case_pack_qty, default_supplier_id);
            CREATE TABLE product_unit(id, name, is_enabled);
            CREATE TABLE warehouse(id, name, is_enabled);
            CREATE TABLE supplier_receipt(item_id, color, case_pack, supplier_id, state);
            CREATE TABLE supplier_series(series_key, supplier_id);
            INSERT INTO stock_document(id,doc_no,doc_type) VALUES
                (1,'GP-1','purchase_in'), (2,'GP-2','purchase_in'),
                (3,'PO-20261230-001','purchase_in'), (4,'PO-4','purchase_in');
            INSERT INTO stock_document_item(id,stock_document_id) SELECT id,id FROM stock_document;
        """)

    @contextmanager
    def transaction(self):
        def query(sql, *args):
            if sql == "START TRANSACTION READ ONLY":
                return
            # Exercise console.transaction's replacement and PyMySQL binding without a server.
            sql = sql.replace("?", "%s")
            self.assertEqual(sql.count("%s"), len(args))
            sql = self.mysql.mogrify(sql, args)
            sql = sql.replace("IF(", "IIF(").replace("DATE_SUB(NOW(),INTERVAL 30 DAY)", "0")
            cursor = self.db.execute(sql)
            if "JOIN stock_document d" in sql:
                self.assertIn("COALESCE(d.doc_no, '') NOT LIKE 'GP-%'", sql)
                self.assertIn("d.doc_no REGEXP '^IN[0-9]{17}(-[0-9a-f]{12})?$'", sql)
                if self.has_gift:
                    self.assertIn("d.gift_request_id IS NULL", sql)
            return cursor

        yield query

    def check_paths(self, expected):
        for options in ({"floor": 0}, {"ids": [1, 2, 3, 4]}, {"period": (1, 200)}, {}):
            with self.subTest(options=options):
                rows = purchase.parallel.read(self.transaction, **options)
                self.assertEqual(sorted(row["id"] for row in rows), expected)

    def test_regexp_question_mark_survives_mysql_binding(self):
        self.has_gift = False
        with patch.object(self.mysql, "mogrify", wraps=self.mysql.mogrify) as bind:
            purchase.parallel.read(self.transaction, ids=[3, 4])
        sql, args = next(call.args for call in bind.call_args_list if "REGEXP" in call.args[0])
        self.assertIn("d.doc_no REGEXP %s", sql)
        self.assertEqual(args, ("^IN[0-9]{17}(-[0-9a-f]{12})?$", 3, 4))

    def test_purchase_in(self):
        self.has_gift = True
        self.db.execute("ALTER TABLE stock_document ADD COLUMN gift_request_id VARCHAR(64)")
        self.db.execute("UPDATE stock_document SET gift_request_id=123 WHERE id IN (2,3)")
        self.check_paths([4])

    def test_raw_markers_checked_before_resolve(self):
        self.has_gift = True
        self.db.execute("ALTER TABLE stock_document ADD COLUMN gift_request_id VARCHAR(64)")
        self.db.execute("UPDATE stock_document SET gift_request_id='' WHERE id=3")
        self.db.execute("UPDATE stock_document SET doc_no='gp-1' WHERE id=1")
        # Simulate a faulty upstream query which returns every row, including gift markers.
        def unfiltered(q):
            return """SELECT i.id,d.doc_type,d.doc_no AS doc,d.gift_request_id AS GIFT_REQUEST_ID
                FROM stock_document_item i JOIN stock_document AS d ON d.id=i.stock_document_id
                WHERE ? IS NOT NULL"""

        with patch.object(purchase.parallel, "receipt_sql", unfiltered), patch.object(
            purchase.parallel, "resolve", side_effect=lambda row, *_: row["id"]
        ):
            self.assertEqual(purchase.parallel.read(self.transaction, floor=0), [4])

    def test_other_enter_old_and_new_numbers_queue_without_gifts(self):
        self.has_gift = True
        old = "IN20261230153000123"
        new = old + "-012345abcdef"
        docs = [(old, None), (new, None), (old[:-1], None), (new[:-1], None),
                (new.upper(), None), (new + "0", None), (old + "-012345abcdeg", None),
                ("GP-1", None), (new, "gift"), (old, "gift")]
        self.db.executescript("""
            DELETE FROM stock_document;
            DELETE FROM stock_document_item;
            ALTER TABLE stock_document ADD COLUMN gift_request_id VARCHAR(64);
            INSERT INTO product_sku(id,sku_no,color,default_supplier_id,unit_id,status,spu_id)
                VALUES(1,'SJ1098','红色',5,1,'active',1);
            INSERT INTO product_spu(id,status,product_type) VALUES(1,'active','normal');
            INSERT INTO product_unit VALUES(1,'件',1);
            INSERT INTO warehouse VALUES(1,'百鑫仓库',1);
        """)
        self.db.executemany("""INSERT INTO stock_document
            (id,doc_no,doc_type,warehouse_id,confirmed_at,gift_request_id)
            VALUES(?,?,'other_enter',1,?,?)""",
            [(i, doc, purchase.clock(), gift) for i, (doc, gift) in enumerate(docs, 1)])
        self.db.execute("""INSERT INTO stock_document_item
            (id,stock_document_id,sku_id,sku_no_snapshot,title_snapshot,unit_id)
            SELECT id,id,1,'SJ1098','刻度半斤',1 FROM stock_document""")
        rows = purchase.parallel.read(self.transaction, floor=0)
        self.assertEqual([r["id"] for r in rows], [1, 2])
        with purchase.store(":memory:") as db:
            rooms = purchase.defaults()
            rooms[0]["vendors"] = [5]
            purchase.put(db, "rooms", rooms)
            route = dict(mode="all", floor=0, since=0, inherit=True,
                         name="测试厂家", group=rooms[0]["name"])
            purchase.put(db, "routes22", {"5": route})
            purchase.parallel.observe(db, rows, {5: "测试厂家"})
            queued = db.execute("SELECT ord FROM jobs WHERE state='queued' ORDER BY ord")
            self.assertEqual([row["ord"] for row in queued], [old, new])

    def test_legacy_schema(self):
        self.has_gift = False
        self.check_paths([3, 4])
