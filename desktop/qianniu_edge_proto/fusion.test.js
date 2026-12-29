const test = require("node:test");
const assert = require("node:assert/strict");
const {columns, spec, printing, align} = require("./extension/fusion.js");

test("Fusion 12 columns, including combined prices and quantities", () => {
  assert.deepEqual(columns(["", "宝贝规格", "单价/数量", "收件信息", "运单号", "合计", "交易状态",
    "付款时间", "打印状态", "订单号", "操作", "买家备注"]), {
    sku:1, qty:2, waybill:4, total:5, status:6, paid:7, print:8, order:9
  });
  for (const name of ["收件信息","收货人","买家","地址","电话","手机","旺旺","备注","留言"])
    assert.deepEqual(columns([name + "商品规格/数量/打印状态"]), {});
  assert.throws(() => columns(["订单号","订单编号"]));
});
test("safe specification tokens only", () => {
  assert.equal(spec("颜色分类:红色;尺码:M"), "红色 M");
  for (const secret of ["王小明","13800000000","红色M１２３４５６","红色M地址","红色M123456789"])
    assert.equal(spec(secret), null);
});
test("unambiguous printing and issuance only", () => {
  for (const [name, expected] of Object.entries({
    "未打印":"none","已打印":"printed","部分打印":"partial","已取号未打":"issued",
    "已取号未打印":"issued","未打印已打印":"unknown","打印失败":"unknown"
  })) assert.equal(printing(name, "未取号"), expected);
  assert.equal(printing("未打印","SF123456789"),"issued");
  assert.equal(printing("未打印",""),"unknown");
});
test("align rowspans without inspecting contents and reject ambiguous column positions", () => {
  const cell = {rowSpan:1, colSpan:1, get nodeValue() {throw Error();}};
  const order = {rowSpan:2, colSpan:1};
  const rows = [{cells:[cell,order,cell]}, {cells:[cell,cell]}];
  assert.equal(align(rows,3)[1][1],order);
  assert.throws(() => align(rows,2));
  assert.throws(() => align([{cells:[{...order,colSpan:3}]}],3));
});

test("same route policy for content script and worker", () => {
  const route = require("./extension/route.js");
  const base = "https://qn.taobao.com/home.htm";
  for (const path of ["/qn-order/unshipped?a=1#x", "#/qn-order/unshipped", "?b=2#!/qn-order"])
    assert.equal(route(base + path), true);
  for (const path of ["", "#/settings", "?next=/qn-order"]) assert.equal(route(base + path), false);
  assert.equal(route("https://example.org/home.htm/qn-order"), false);
});

test("product titles survive but private values are checked before shortening", () => {
  for (const name of ["武夷岩茶礼盒250g×2罐","金色铝箔泡袋100只","牛皮纸自封袋"]) {
    assert.equal(spec(name),name);
  }
  assert.equal(spec("茶叶礼盒".repeat(12)).length,40);
  for (const value of ["茶叶礼盒".repeat(11)+"13912345678","泡袋138-1234-5678",
    "礼盒福建省福州市","茶叶幸福路8号","茶叶备注张三","茶叶微信ABC"]) {
    assert.equal(spec(value), null);
  }
});

test("separate express and delivery slip state and ignore merchant code", () => {
  const {expressState, printToolItem} = require("./extension/fusion.js");
  assert.equal(expressState(["未打快递单", "已打发货单"]), "unprinted");
  assert.equal(expressState(["已打快递单", "未打发货单"]), "printed");
  assert.equal(expressState(["未打发货单"]), "unknown");
  const sku = "示例泡袋-AB12345;50个;80mm×120mm";
  const tokens = ["茶叶包装", sku, "商家编码", "internal", "x", "2"];
  assert.deepEqual(printToolItem(tokens), {sku, qty:2});
  assert.equal(printToolItem([...tokens,"x","3"]).qty,null);
  tokens[1] = "泡袋13812345678";
  assert.equal(printToolItem(tokens).sku,null);
});
