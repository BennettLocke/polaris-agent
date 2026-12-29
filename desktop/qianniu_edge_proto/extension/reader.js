function readFakePage(table) {
  const number = value => {
    if (!/^[0-9]{1,16}$/.test(value)) throw Error();
    return Number(value);
  };
  const date = value => {
    if (value === "-") return null;
    if (!/^20\d\d-\d\d-\d\d$/.test(value)) throw Error();
    return value;
  };
  const allowed = (value, choices) => {
    if (!choices.includes(value)) throw Error();
    return value;
  };
  const id = (value, prefix) => {
    if (!new RegExp("^" + prefix + "[0-9]{1,6}$").test(value)) throw Error();
    return value;
  };
  const t = table.dataset;
  const rows = Array.from(table.querySelectorAll(":scope > tbody > tr"), tr => {
    const d = tr.dataset;
    return {
      shop: id(d.shop,"S"), order: id(d.order,"O"), parcel: id(d.parcel,"P"), line: id(d.line,"L"),
      sku: allowed(d.sku, ["RED","BLUE","WHITE"]), qty: number(d.qty),
      orderState: allowed(d.orderState, ["pending","refund","cancel","pickup","unknown"]),
      printState: allowed(d.printState, ["none","printed","partial","unknown"]),
      numberState: allowed(d.numberState, ["none","issued","unknown"]),
      merge: allowed(d.merge, ["ok","conflict"]), due: date(d.due), paid: date(d.paid)
    };
  });
  return {revision:number(t.revision), updated:number(t.updated), page:number(t.page),
    size:number(t.size), total:number(t.total), pages:number(t.pages),
    filter:allowed(t.filter,["ship"]), rows};
}
if (typeof module !== "undefined") module.exports = readFakePage;
