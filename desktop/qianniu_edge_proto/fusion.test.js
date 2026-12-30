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
  for (const name of ["商品/规格","商品及规格","规格型号","商品SKU"])
    assert.deepEqual(columns([name]), {sku:0});
  assert.throws(() => columns(["订单号","订单编号"]));
});
test("safe specification tokens only", () => {
  assert.equal(spec("颜色分类:红色;尺码:M"), "颜色分类:红色;尺码:M");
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

test("product titles survive without truncating or exposing private values", () => {
  for (const name of ["武夷岩茶礼盒250g×2罐","金色铝箔泡袋100只","牛皮纸自封袋"]) {
    assert.equal(spec(name),name);
  }
  assert.equal(spec("茶叶礼盒".repeat(20)).length,80);
  assert.equal(spec("茶叶礼盒".repeat(20)+"茶"),null);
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
  assert.deepEqual(printToolItem(tokens), {sku:"茶叶包装 " + sku, qty:2});
  assert.equal(printToolItem([...tokens,"x","3"]).qty,null);
  tokens[1] = "泡袋13812345678";
  assert.equal(printToolItem(tokens).sku,null);
});

test("keep shop specifications and preserve spaces inside packaging dimensions", () => {
  const {printToolItem} = require("./extension/fusion.js");
  for (const sku of ["坑涧肉桂-SJ00900;100个;55MM×150MM", "喜悦 半斤-卡其色",
    "纯色泡袋 170mm × 2", "【春】[A款]（双罐）·茶_50%+1.5/2，金色、红色", "武夷礼盒-XY32109;80个;90mm×180mm"]) {
    assert.equal(spec(sku), sku);
    assert.deepEqual(printToolItem(["商品",sku,"商家编码","neverSend","×","3"]), {sku,qty:3});
  }
  assert.equal(spec(" 喜悦　 半斤-卡其色 "), "喜悦 半斤-卡其色");
  assert.deepEqual(printToolItem(["商品","商家编码","neverSend","×","3"]), {sku:null,qty:3});
});

test("reject contact, order and injection strings even inside a valid product column", () => {
  for (const bad of ["礼盒138 1234 5678","泡袋138.1234.5678","礼盒12345678901234567X",
    "茶叶13912345678","礼盒1234567890123456789","礼盒收 件 人张三","礼盒地-址","礼盒旺旺号abc",
    "泡袋\nB002","茶叶\t礼盒","茶叶\u200b包装","茶叶\u0000","泡袋@全体","茶叶https://example.com"]) {
    assert.equal(spec(bad),null,bad);
  }
  assert.deepEqual(columns(["订单号规格","买家备注商品信息","收件信息SKU","地址规格"]), {});
});

test("header controls do not widen business labels or expose private columns", () => {
  const {normalizeHeader} = require("./extension/fusion.js");
  const names = ["商品信息设置", "商品信息 设置", "排序付款时间", "打印状态筛选", "合计排序", "订单号设置"];
  assert.deepEqual(names.map(normalizeHeader),
    ["商品信息", "商品信息", "付款时间", "打印状态", "合计", "订单号"]);
  for (const name of ["收件信息","收件人","电话","地址","旺旺","买家备注"]) {
    assert.deepEqual(columns([normalizeHeader("设置商品信息" + name + "打印状态筛选")]), {});
  }
  for (const name of ["商品信息其他", "商品设置信息", "订单号详情"])
    assert.deepEqual(columns([normalizeHeader(name)]), {});
});

test("title, variant, merchant metadata and price are independent of quantity", () => {
  const {printToolItem:item} = require("./extension/fusion.js");
  for (const price of ["¥28.00", "28.00元", "28.00"]) {
    const fields = ["包邮","茶叶泡袋","金色 55MM×150MM",price];
    assert.deepEqual(item(fields), {sku:"茶叶泡袋 金色 55MM×150MM",qty:null});
    assert.deepEqual(item([...fields,"×3"]), {sku:"茶叶泡袋 金色 55MM×150MM",qty:3});
  }
  assert.deepEqual(item(["双罐礼盒","300×195×73","数量：4"]), {sku:"双罐礼盒 300×195×73",qty:4});
  assert.deepEqual(item(["茶叶礼盒","商家编码","internal","×","6"]), {sku:null,qty:6});
  assert.deepEqual(item(["定制文字","不可外传","×2"]), {sku:null,qty:2});
  for (const unsafe of ["泡袋138-1234-5678","礼盒123456789012","礼盒https://example.com",
    "定制文字内容","印字内容","礼盒example.cn","促销特价礼盒"]) {
    assert.deepEqual(item([unsafe,"金色","x","1"]), {sku:"金色",qty:1});
    assert.deepEqual(item(["茶叶礼盒",unsafe,"x","1"]), {sku:null,qty:1});
  }
});
