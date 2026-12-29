const test = require("node:test");
const assert = require("node:assert/strict");
const {route, fingerprint} = require("./probe/schema.js");
const vocab = require("./probe/vocab.json");

test("only canonical route prefixes, never identifiers or query", () => {
  for (const path of vocab.paths) {
    assert.equal(route(path + "/123456?x=secret#secret", vocab.paths), path);
    assert.equal(route(path + "bad", vocab.paths), undefined);
  }
  assert.equal(route("https://example.org/home.htm/qn-order/", vocab.paths), undefined);
});

test("mask unknown classes, attributes and labels without reading cell values", () => {
  function node(value) {
    return {classList:["next-table","secret"], getAttributeNames:()=>["data-id","data-secret","title"],
      getAttribute:()=>assert.fail(),childNodes:[{}],firstChild:{nodeType:3,nodeValue:value}};
  }
  const doc = {querySelectorAll:()=>["已打印","商品","共 123456 条","secret"].map(node)};
  const msg = fingerprint(doc, vocab.paths[0], vocab);
  assert.deepEqual(msg.tables[0], {classes:["next-table","<masked>"],data:["data-id","<masked>"]});
  assert.equal(msg.badges[0], "已打印");
  assert.equal(msg.headers[1], "商品");
  assert.equal(msg.totals[2], "共#条");
  assert.doesNotMatch(JSON.stringify(msg), /123456|secret/);
});

test("a broken table preserves other sections and only reports an extension line", () => {
  const error = new TypeError("secret");
  error.stack = "TypeError: secret\n    at fingerprint (chrome-extension://" + "a".repeat(32) + "/schema.js:54:2)";
  const doc = {querySelectorAll(selector) {
    if (selector.startsWith("table,")) throw error;
    if (selector.startsWith("th,")) return [{childNodes:[{}],firstChild:{nodeType:3,nodeValue:"商品"}}];
    return [];
  }};
  const result = fingerprint(doc,vocab.paths[0],vocab);
  assert.deepEqual(result.error,{name:"TypeError",file:"schema",line:54});
  assert.deepEqual(result.headers,["商品"]);
  assert.doesNotMatch(JSON.stringify(result),/secret|chrome-extension/);
});

test("hidden login elements are ignored, visible challenges stop", () => {
  const {visibleGate} = require("./probe/schema.js");
  for (const visible of [false,true]) {
    const el = {getClientRects:()=>[{}],checkVisibility:()=>visible};
    const doc = {querySelectorAll:selector=>selector.includes(".nc-container") ? [el] : []};
    assert.equal(visibleGate(doc),visible ? "slider" : null);
  }
});

test("UI structure is composable, opaque identifiers are masked", () => {
  const {structural} = require("./probe/schema.js");
  for (const name of ["next-table-cell-wrapper","orderItem-title","_order__detail","pagination-total"]) {
    assert.ok(structural(name,false,vocab));
  }
  assert.ok(structural("data-row-index",true,vocab));
  for (const name of ["王小明","buyerSecret","order-123456789","a3bcd4ef0123","row-Wang123","order-张三"]) {
    assert.equal(structural(name,false,vocab),false);
  }
});

test("labels and pager use nested nodes, not arbitrary short strings", () => {
  const node = value => ({childNodes:[{nodeType:3,nodeValue:value}]});
  const doc = {querySelectorAll:()=>[" 买家 信息 ","王小明","Wang123","订单号123456","共 57 条","等待发货"].map(node)};
  const msg=fingerprint(doc,vocab.paths[0],vocab);
  assert.deepEqual(msg.headers.slice(0,4),["买家信息","<masked>","<masked>","<masked>"]);
  assert.equal(msg.totals[4],"共#条");
  assert.equal(msg.badges[5],"等待发货");
  assert.doesNotMatch(JSON.stringify(msg), /王小明|Wang123|123456/);
});
