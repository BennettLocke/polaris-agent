const test = require("node:test");
const assert = require("node:assert/strict");
const read = require("./extension/reader.js");

function table() {
  const dataset = {shop:"S1", order:"O1", parcel:"P1", line:"L1", sku:"BLUE", qty:"2",
    orderState:"pending", printState:"none", numberState:"none", merge:"ok",
    due:"2026-12-29", paid:"-"};
  const row = {dataset, get textContent() { throw Error("read private text"); }};
  Object.defineProperty(dataset, "buyer", {enumerable:true, get() { throw Error("read buyer"); }});
  return {dataset:{revision:"1", updated:"123", page:"1", size:"1", pages:"1", total:"1", filter:"ship"},
    querySelectorAll: () => [row]};
}
test("only reads typed fields", () => {
  const page = read(table());
  assert.equal(page.rows[0].qty, 2);
  assert.equal(page.rows[0].paid, null);
  assert.equal(Object.keys(page.rows[0]).length, 12);
});
for (const [key,value] of Object.entries({order:"13800000000",sku:"备注",qty:"1.2",paid:"地址",merge:"other"})) {
  test("reject " + key, () => {
    const source = table();
    source.querySelectorAll()[0].dataset[key] = value;
    assert.throws(() => read(source));
  });
}
