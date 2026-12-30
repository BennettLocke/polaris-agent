import json
import threading
from http.client import HTTPConnection
from pathlib import Path

import pytest

from desktop.qianniu_edge_proto import receiver as r

NOW = 1798516800
TODAY = r.day(NOW)


def row(**changes):
    return dict(
        {
            "shop": "S1",
            "order": "O1",
            "parcel": "P1",
            "line": "L1",
            "sku": "RED",
            "qty": 2,
            "orderState": "pending",
            "printState": "none",
            "numberState": "none",
            "merge": "ok",
            "due": TODAY,
            "paid": TODAY,
        },
        **changes,
    )


def page(i=1, **changes):
    return dict(
        {
            "filter": "ship",
            "revision": 1,
            "updated": NOW,
            "page": i,
            "pages": 2,
            "total": 2,
            "size": 1,
            "rows": [row(parcel=f"P{i}", line=f"L{i}")],
        },
        **changes,
    )


def test_minimal_permissions():
    ext = Path(r.__file__).parent / "extension"
    manifest = json.loads((ext / "manifest.json").read_text())
    assert manifest["manifest_version"] == 3
    assert manifest["permissions"] == ["storage", "alarms", "tabs"]
    assert manifest["host_permissions"] == ["http://127.0.0.1/*"]
    assert manifest["content_scripts"][0]["world"] == "ISOLATED"
    for path in ext.glob("*.js"):
        source = path.read_text()
        if path.name == "worker.js":
            assert source.count("chrome.tabs.reload(tab.id)") == 1
            source = source.replace("chrome.tabs.reload(tab.id)", "")
        for api in (
            ".focus(", "chrome.windows", "tabs.update", "dispatchEvent", "KeyboardEvent",
            ".click(",
            ".print(",
            ".reload(",
            "setInterval",
            "document.cookie",
            "innerText",
            "textContent",
            "innerHTML",
        ):
            assert api not in source


@pytest.mark.parametrize(
    "changes",
    [
        {"rows": []},
        {"total": 3},
        {"size": 2},
        {"pages": 3},
        {"updated": NOW - 1},
        {"revision": 2},
        {"rows": [row()]},
        {"page": 3},
    ],
)
def test_incomplete(changes):
    b = r.Batch()
    assert b.summary(NOW)["状态"] == "清单不全"
    b.accept(page(), NOW)
    assert b.summary(NOW)["状态"] == "清单不全"
    b.accept(page(2, **changes), NOW)
    assert "待打印包裹数" not in b.summary(NOW)


def test_no_false_zero_or_replay():
    b = r.Batch()
    b.accept(page(pages=1, total=0, rows=[]), NOW)
    assert b.summary(NOW)["状态"] == "清单不全"
    for i in (2, 1):
        assert b.accept(page(i, revision=2), NOW)
    assert b.summary(NOW)["待打印包裹数"] == 2
    assert not b.accept(page(), NOW)
    assert not b.accept(page(revision=2), NOW + 301)
    assert b.summary(NOW + 301)["状态"] == "数据过期"
    assert not b.accept(page(revision=2, rows=[row(qty=3)]), NOW)
    assert b.summary(NOW)["状态"] == "清单不全"


def test_midnight():
    b = r.Batch()
    last = NOW - NOW % 86400 + 16 * 3600 - 1
    b.accept(page(pages=1, total=1, updated=last), last)
    assert b.summary(last + 1)["状态"] == "数据过期"


@pytest.mark.parametrize("gate", r.ALERTS)
def test_latch(gate):
    b = r.Batch()
    assert b.accept({"alert": gate}, NOW)
    assert not b.accept({"alert": gate}, NOW)
    assert not b.accept(page(), NOW)
    assert b.summary(NOW)["状态"] == "异常停读 " + gate


def test_merge_and_exclusions():
    rows = [
        row(),
        row(),
        row(line="L2", order="O2", sku="BLUE", qty=1),
        row(shop="S2", due=r.day(NOW - 86400)),
    ]
    for i, change in enumerate(
        [{"orderState": state} for state in ("pickup", "refund", "cancel")]
        + [{"printState": "printed"}, {"due": r.day(NOW + 86400)}],
        10,
    ):
        rows.append(row(parcel=f"P{i}", line=f"L{i}", **change))
    out = r.aggregate(rows, TODAY)
    assert out == {
        "待打印包裹数": 2,
        "分规格件数": {"红色 M": 4, "蓝色 L": 1},
        "其中今日付款": ["B001", "B002"],
        "需人工核对": [],
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"numberState": "issued"},
        {"printState": "partial"},
        {"merge": "conflict"},
        {"orderState": "unknown"},
        {"due": None},
        {"numberState": "unknown"},
        {"printState": "unknown"},
    ],
)
def test_review(changes):
    out = r.aggregate([row(**changes)], TODAY)
    assert out["待打印包裹数"] == 0 and out["需人工核对"]


@pytest.mark.parametrize(
    "other", [row(qty=3), row(parcel="P2"), row(line="L2", printState="printed")]
)
def test_conflict(other):
    out = r.aggregate([row(), other], TODAY)
    assert out["待打印包裹数"] == 0 and out["需人工核对"]


@pytest.mark.parametrize(
    "bad",
    [
        page(phone="abc"),
        page(rows=[row(address="abc")]),
        page(rows=[row(qty=True)]),
        page(rows=[row(sku="客户留言")]),
        page(rows=[row(order="13800000000")]),
        page(updated=NOW + 1),
        page(filter="other"),
        page(rows=[row(paid="2026-02-30")]),
        {"alert": "任意文本"},
    ],
)
def test_schema(bad):
    with pytest.raises(ValueError):
        r.Batch().accept(bad, NOW)


def test_http(capsys):
    with r.server("a" * 32) as http:
        thread = threading.Thread(target=http.serve_forever, args=(0.02,))
        thread.start()

        def post(data, **headers):
            conn = HTTPConnection("127.0.0.1", http.server_port, timeout=2)
            defaults = {
                "Content-Type": "application/json",
                "Origin": http.origin,
                "Authorization": "Bearer " + http.token,
            }
            conn.request("POST", "/snapshot", json.dumps(data).encode(), defaults | headers)
            response = conn.getresponse()
            response.read()
            conn.close()
            return response.status

        try:
            assert post(page(), Origin="https://example.org") == 403
            assert post(page(), Authorization="Bearer wrong") == 403
            assert post(page(), Host="elsewhere") == 403
            assert post(page(), **{"Content-Type": "text/plain"}) == 400
            assert post("x" * r.LIMIT) == 413
            assert post(page(name="private")) == 400
            msg = page(updated=http.started)
            assert post(msg) == 204
            assert post(msg) == 409
            logs = capsys.readouterr().out
            assert "403 origin" in logs and "403 auth" in logs and "400 schema" in logs
            assert all(x not in logs for x in (http.token, "private", "example.org", "wrong"))
        finally:
            http.shutdown()
            thread.join()


def test_probe_one_shot(tmp_path):
    from desktop.qianniu_edge_proto import probe_receiver as probe

    with probe.prepare(tmp_path) as http:
        manifest = json.loads((tmp_path / "schema-extension" / "manifest.json").read_text())
        assert manifest["permissions"] == ["storage"]
        assert manifest["host_permissions"] == ["http://127.0.0.1/*"]
        assert manifest["content_scripts"][0]["world"] == "ISOLATED"
        with pytest.raises(ValueError):
            http.batch.accept({"alert": "error"}, NOW)
        alert = {"path": "/home.htm/qn-order", "alert": "slider"}
        assert http.batch.accept(alert, NOW)
        assert not http.batch.accept({"alert": "error"}, NOW)
        assert json.loads((tmp_path / "schema_probe.json").read_text()) == alert
        with pytest.raises(FileExistsError):
            probe.prepare(tmp_path)


@pytest.mark.parametrize(
    "bad",
    [
        {"path": "/home.htm/qn-order/123456"},
        {"extra": "secret"},
        {"rows": [{"classes": [], "data": ["data-secret"]}]},
        {"tables": [{"classes": ["secret"], "data": []}]},
        {"headers": ["secret"]},
        {"headers": ["王小明"]},
        {"headers": ["订单号123456"]},
        {"tables": [{"classes": ["row-13912345678"], "data": []}]},
        {"rows": [{"classes": ["next-table-abcdef123456"], "data": []}]},
        {"rowShape": {"count": True, "columns": []}},
        {
            "rowShape": {
                "count": 1,
                "columns": [{"classes": ["buyerSecret"], "badges": [], "quantity": False}],
            }
        },
        {
            "rowShape": {
                "count": 1,
                "columns": [{"classes": [], "badges": ["王小明"], "quantity": False}],
            }
        },
        {"rowShape": {"count": 1, "columns": [{"classes": [], "badges": [], "quantity": "×3"}]}},
        {
            "rowShape": {
                "count": 1,
                "columns": [{"classes": [], "badges": [], "quantity": True, "text": "secret"}],
            }
        },
        {"totals": ["共123456条"]},
        {"badges": ["secret"]},
        {"pagination": [{"classes": [], "data": [], "title": "secret"}]},
        {"headers": ["商品"] * 13},
        {"alert": "secret"},
        {"error": {"name": "TypeError", "file": "schema", "line": 1, "message": "secret"}},
        {"error": {"name": "secret", "file": "schema", "line": 1}},
        {"error": {"name": "Error", "file": "watch", "line": True}},
        {
            "frames": [
                {
                    "classes": [],
                    "data": [],
                    "sandbox": True,
                    "srcdoc": False,
                    "parent": None,
                    "src": "secret",
                }
            ]
        },
        {"containers": [{"classes": ["secret"], "data": []}]},
    ],
)
def test_probe_strict_schema(tmp_path, bad):
    from desktop.qianniu_edge_proto import probe_receiver as probe

    capture = probe.Capture(tmp_path / "schema_probe.json")
    msg = {
        "path": "/home.htm/qn-order",
        "tables": [],
        "frames": [],
        "containers": [],
        "rows": [],
        "rowShape": {
            "count": 1,
            "columns": [{"classes": ["orderItem-title"], "badges": ["未打印"], "quantity": True}],
        },
        "pagination": [],
        "headers": ["商品"],
        "totals": ["共#条"],
        "badges": ["待发货"],
    }
    with pytest.raises(ValueError):
        capture.accept(msg | bad, NOW)
    assert not capture.path.exists()
    assert capture.accept(msg, NOW)
    assert json.loads(capture.path.read_text(encoding="utf8")) == msg


def live_page(i=1, **changes):
    item = {
        "order": i,
        "parcel": i,
        "sku": "红色 M",
        "qty": 2,
        "printing": "none",
        "status": "pending",
        "paid": TODAY,
        "due": TODAY,
    }
    item.update(changes)
    return {
        "filter": "fusion",
        "session": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "state": "orders",
        "page": i,
        "pages": 2,
        "size": 1,
        "total": 2,
        "rows": [item],
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("sku", "红色 M 13812345678"),
        ("sku", "张三"),
        ("order", 13812345678),
        ("qty", True),
        ("printing", "未打印"),
        ("buyer", "隐私"),
    ],
)
def test_live_reject_untrusted_fields(field, value):
    with pytest.raises(ValueError):
        r.Batch().accept(live_page(**{field: value}), NOW)


def test_live_review_group_and_ttl():
    b = r.Batch()
    first = live_page()
    first["rows"].append(dict(first["rows"][0], sku="蓝色 L", qty=1))
    assert b.accept(first, NOW)
    assert "总包裹数" not in r.checklist(b.summary(NOW))
    assert b.accept(live_page(2, printing="issued"), NOW + 1)
    text = r.checklist(b.summary(NOW + 1))
    assert "1. B001 红色 M × 2、蓝色 L × 1" in text
    assert "总包裹数 1" in text and "已取号未打" in text
    assert b.summary(NOW + 301)["状态"] == "数据过期"


@pytest.mark.parametrize(
    "change",
    [
        {"printing": "partial"},
        {"status": "unknown"},
        {"due": None},
        {"parcel": None},
        {"qty": None},
        {"sku": None},
        {"printing": "unknown"},
    ],
)
def test_live_manual_review(change):
    b = r.Batch()
    b.accept(live_page(**change), NOW)
    b.accept(live_page(2, printing="printed"), NOW)
    summary = b.summary(NOW)
    assert len(summary["需人工核对"]) == 1 and not summary["待打印包裹数"]


@pytest.mark.parametrize("case", ["repeat", "changed", "mixed", "missing", "empty", "loading"])
def test_live_fail_closed(case):
    b = r.Batch()
    first = live_page()
    b.accept(first, NOW)
    second = live_page(2)
    if case == "repeat":
        second["rows"] = first["rows"]
    elif case == "mixed":
        second["session"] = second["session"].replace("a", "b")
    elif case == "missing":
        second["total"] = 3
    b.accept(second, NOW)
    if case == "changed":
        b.accept(live_page(qty=3), NOW)
    if case in ("empty", "loading"):
        b.accept({"filter": "fusion", "session": first["session"], "state": case}, NOW)
    assert "待打印包裹数" not in b.summary(NOW)


def test_live_loading_transition_and_duplicate_lines():
    b = r.Batch()
    first = live_page()
    first["rows"] *= 2
    b.accept(first, NOW)
    b.accept({"filter": "fusion", "session": first["session"], "state": "loading"}, NOW)
    assert b.summary(NOW)["状态"] == "加载中"
    b.accept(live_page(2), NOW)
    result = b.summary(NOW)
    assert result["待打印包裹数"] == 1 and "重复子单" in result["需人工核对"][0]


def test_fusion_diagnostics():
    batch = r.Batch()
    diag = {"stage": "table", "reason": "no_rows", "tablesCount": 4, "rowsCount": 0}
    msg = {
        "filter": "fusion",
        "session": live_page()["session"],
        "state": "loading",
        "diagnostic": diag,
    }
    assert batch.accept(msg, NOW)
    assert batch.summary(NOW)["诊断"] == diag
    assert "table/no_rows tablesCount=4 rowsCount=0" in r.checklist(batch.summary(NOW))
    for bad in (
        {"reason": "私人信息"},
        {"stage": []},
        {"rowsCount": True},
        {"tablesCount": 123456789},
        {"buyer": "x"},
    ):
        with pytest.raises(ValueError):
            batch.accept(dict(msg, diagnostic=diag | bad), NOW)
    batch.accept(live_page(), NOW)
    assert "诊断" not in batch.summary(NOW)


def test_live_product_and_structure():
    b = r.Batch()
    table = {
        "thCount": 12,
        "trCount": 1,
        "tbodyTrCount": 0,
        "tdMaxInRow": 0,
        "topClasses": ["next-table-header"],
    }
    diag = {
        "stage": "table",
        "reason": "no_rows",
        "tablesCount": 1,
        "rowsCount": 0,
        "tableSummaries": [table],
        "roleRowCount": 0,
        "nextRowCount": 0,
        "iframeCount": 1,
        "cardCount": 0,
    }
    msg = {
        "filter": "fusion",
        "session": live_page()["session"],
        "state": "loading",
        "diagnostic": diag,
    }
    assert b.accept(msg, NOW)
    assert "next-table-header" in r.checklist(b.summary(NOW))
    for bad in (
        {"topClasses": ["buyer-123"]},
        {"trCount": True},
        {"tdMaxInRow": 10000},
        {"text": "私密"},
    ):
        with pytest.raises(ValueError):
            b.accept(msg | {"diagnostic": diag | {"tableSummaries": [table | bad]}}, NOW)
    for name in (
        "礼盒138-1234-5678",
        "礼盒福建省福州市",
        "泡袋长安路8号",
        "礼盒" * 41,
        "泡袋备注王某",
    ):
        with pytest.raises(ValueError):
            b.accept(live_page(sku=name), NOW)
    b.accept(live_page(sku="武夷岩茶礼盒250g×2罐"), NOW)
    b.accept(live_page(2, sku="金色铝箔泡袋100只"), NOW)
    text = r.checklist(b.summary(NOW))
    assert "武夷岩茶礼盒250g×2罐 × 2" in text and "金色铝箔泡袋100只 × 2" in text


def test_visible_print_tool_is_not_a_package_total():
    b = r.Batch()
    sku = "示例泡袋-AB12345;50个;80mm×120mm"
    item = {"order": 1, "sku": sku, "qty": 2, "printing": "unprinted"}
    msg = {
        "filter": "fusion",
        "session": live_page()["session"],
        "state": "visible",
        "page": 1,
        "rows": [item],
    }
    for bad in ("示例泡袋-AB13812345678;50个;80mm×120mm", "地址-AB12345;50个;80mm×120mm"):
        with pytest.raises(ValueError):
            b.accept(msg | {"rows": [item | {"sku": bad}]}, NOW)
    b.accept(msg, NOW)
    summary = b.summary(NOW)
    assert "待打印包裹数" not in summary and summary["状态"] == "清单不全"
    assert f"B001 {sku} × 2（快递单未打）" in r.checklist(summary)
    assert b.summary(NOW + 301)["状态"] == "数据过期"
    b.accept(live_page(2), NOW)
    assert b.summary(NOW)["状态"] == "清单不全"
