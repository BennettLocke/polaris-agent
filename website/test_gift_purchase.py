"""Exercise the receipt query against both generations of the ERP schema."""

import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import purchase


class GiftPurchase(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.create_function("UNIX_TIMESTAMP", 1, int)
        db.create_function("FROM_UNIXTIME", 1, int)
        db.create_function("REGEXP", 2, lambda pattern, value: False)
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
            # Match console.transaction's PyMySQL percent escaping and translate MySQL functions.
            sql = sql % ()
            sql = sql.replace("IF(", "IIF(").replace("DATE_SUB(NOW(),INTERVAL 30 DAY)", "0")
            cursor = self.db.execute(sql, args)
            if "JOIN stock_document d" in sql:
                self.assertIn("COALESCE(d.doc_no, '') NOT LIKE 'GP-%'", sql)
                if self.has_gift:
                    self.assertIn("d.gift_request_id IS NULL", sql)
            return cursor

        yield query

    def check_paths(self, expected):
        for options in ({"floor": 0}, {"ids": [1, 2, 3, 4]}, {"period": (1, 200)}, {}):
            with self.subTest(options=options):
                rows = purchase.parallel.read(self.transaction, **options)
                self.assertEqual(sorted(row["id"] for row in rows), expected)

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
            return """SELECT i.id,d.doc_no AS doc,d.gift_request_id AS GIFT_REQUEST_ID
                FROM stock_document_item i JOIN stock_document AS d ON d.id=i.stock_document_id
                WHERE 1=1"""

        with patch.object(purchase.parallel, "receipt_sql", unfiltered), patch.object(
            purchase.parallel, "resolve", side_effect=lambda row, *_: row["id"]
        ):
            self.assertEqual(purchase.parallel.read(self.transaction, floor=0), [4])

    def test_legacy_schema(self):
        self.has_gift = False
        self.check_paths([3, 4])
