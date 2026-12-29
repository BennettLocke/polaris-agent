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
