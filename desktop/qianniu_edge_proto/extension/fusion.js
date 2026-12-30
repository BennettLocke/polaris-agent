// Only walk text nodes of explicitly selected cells. Never serialize a row.
function label(cell) {
  if (!cell) return "";
  if (cell.querySelector("table")) throw Error();
  const walker = cell.ownerDocument.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  let value = "", node;
  while ((node = walker.nextNode())) {
    value += node.nodeValue;
    if (value.length > 256) throw Error();
  }
  return value.normalize("NFKC").replace(/\s/g, "");
}

const privateHeader = /收件|收货|买家|地址|电话|手机|旺旺|备注|留言|联系|姓名/;
// Keep the full header for privacy checks, even when a control contains text.
function normalizeHeader(text) {
  const name = text.replace(/\s/g, "");
  if (privateHeader.test(name)) return name;
  return name.replace(/^(?:设置|排序|筛选)+|(?:设置|排序|筛选)+$/g, "");
}

function columns(headers) {
  const result = {};
  const fields = {
    order:/^(订单号|订单编号|交易编号)$/, print:/打印状态|是否打印|面单状态/,
    paid:/付款时间|支付时间/, total:/^合计/, due:/最晚发货|发货期限|承诺发货/,
    product:/^(商品|宝贝)(信息|名称|详情|明细)?$/,
    sku:/^(?:(?:商品|宝贝)?(?:规格|SKU)(?:信息|名称|详情|属性|型号)?|商品属性|商品[及\/]规格)$/i,
    qty:/数量|件数/, waybill:/运单|物流单号|快递单号|取号/, logistics:/^物流(信息|状态)?$/,
    status:/交易状态|订单状态|发货状态|^状态$/, parcel:/^包裹(号|编号)$/,
    after:/售后|退款状态/
  };
  headers.forEach((name, index) => {
    if (privateHeader.test(name)) return;
    for (const [key, pattern] of Object.entries(fields)) {
      if (!pattern.test(name)) continue;
      if (Object.hasOwn(result, key)) throw Error();
      result[key] = index;
    }
  });
  return result;
}

// Keep product spacing and punctuation. Never truncate a value before privacy checks.
function spec(value) {
  if (typeof value !== "string" || /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(value)) return null;
  value = value.normalize("NFC").replace(/[ \u00a0\u3000]+/g, " ").trim();
  if (!/^[一-鿿A-Za-z0-9 +()（）\[\]【】,，、.:：;；_\/×*·%\-]{1,80}$/.test(value) || !/[一-鿿A-Za-z]/.test(value)) return null;
  if (/收件|收货|收信|寄件|买家|客户姓名|地址|住址|电话|手机|旺旺|淘宝号|账号|备注|留言|联系|姓名|身份证|证件号|邮编|门牌|小区|单元|街道|先生|女士|微信|快递|物流|运单|订单|交易编号|[省市县路街巷村镇栋楼室]|区.{0,15}[0-9]|[0-9]号|https?|www|[0-9]{7}|[0-9](?:[^一-鿿A-Za-z0-9]*[0-9]){9}|打印状态/i.test(value) ||
      /收件|收货|地址|电话|手机|旺旺|备注|留言|联系|姓名|买家|身份证|微信|订单/.test(value.replace(/[^一-鿿A-Za-z0-9]/g,""))) return null;
  if (/^[一-鿿]{1,3}$/.test(value) && !/[茶盒袋罐装包纸膜色]/.test(value)) return null;
  return value;
}

function productText(cell) {
  if (!cell || cell.querySelector("table")) return "";
  const walker = cell.ownerDocument.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  let text = "", node;
  while ((node = walker.nextNode())) {
    if (!node.nodeValue.trim()) continue;
    text += node.nodeValue;
    if (text.length > 256) return "\n";
  }
  return text;
}

function printing(value, waybill) {
  const state = new Map([["未打印","none"], ["已打印","printed"], ["部分打印","partial"],
    ["已取号未打","issued"], ["已取号未打印","issued"]]).get(value) || "unknown";
  if (state !== "none") return state;
  if (["-","--","未取号","无","暂无运单"].includes(waybill)) return state;
  return /已取号|[0-9]{6}/.test(waybill) ? "issued" : "unknown";
}

function pagination(root) {
  const active = root.querySelectorAll('.next-pagination-item.next-current,.next-pagination-item.next-selected,.next-pagination-item.next-active,[aria-current="page"]');
  const size = label(root.querySelector(".next-pagination-size-selector"));
  const total = label(root.querySelector(".next-pagination-total")) || label(root);
  const text = label(root);
  const ratio = text.match(/(\d+)\/(\d+)页/);
  const pages = text.match(/共(\d+)页/);
  const page = active.length === 1 ? Number(label(active[0])) : !active.length && Number(ratio?.[1]);
  if (ratio && (page !== Number(ratio[1]) || (pages && Number(pages[1]) !== Number(ratio[2])))) throw Error();
  return {
    page,
    size:Number(size.match(/^(?:每页)?(\d+)(?:条(?:\/页)?)?$/)?.[1]),
    total:Number(total.match(/共(\d+)(?:条|笔|个订单|单|项)/)?.[1]),
    pages:pages ? Number(pages[1]) : ratio ? Number(ratio[2]) : null
  };
}

const fixed = ".next-table-fixed-left,.next-table-fixed-right,.next-table-lock-left,.next-table-lock-right";
const cardSelector = '.next-table-row,[role="row"],.order-card,.order-item';
function structure(doc) {
  const count = selector => Math.min(9999, doc.querySelectorAll(selector).length);
  return {
    nextRowCount:count(".next-table-row"), roleRowCount:count('[role="row"]'),
    iframeCount:count("iframe"), cardCount:count(".order-card,.order-item"),
    tableSummaries:[...doc.querySelectorAll("table")].slice(0,12).map(table => {
      const rows = [...table.rows];
      const topClasses = ["next-table","next-table-header","next-table-body","next-table-lock-left",
        "next-table-lock-right","next-table-fixed-left","next-table-fixed-right","order-card","order-item"]
        .filter(name => table.closest("." + name));
      return {topClasses, thCount:Math.min(9999, rows.reduce((n,r) => n + r.querySelectorAll(":scope > th").length,0)),
        trCount:Math.min(9999,rows.length),
        tbodyTrCount:Math.min(9999,[...table.tBodies].reduce((n,b) => n + b.rows.length,0)),
        tdMaxInRow:Math.min(9999,rows.reduce((n,r) => Math.max(n,r.querySelectorAll(":scope > td").length),0))};
    })
  };
}

function bodyRows(root, table, names, diag) {
  const top = el => !el.closest("td,th," + fixed);
  const width = names.length;
  const same = [...table.tBodies].flatMap(b => [...b.rows]);
  if (same.some(row => row.cells.length > 1)) return same;
  // Prefer a named body, including a sibling of a detached header wrapper.
  const scopes = [...root.querySelectorAll(".next-table-body")].filter(top);
  if (!scopes.length) {
    for (const node of [root, table.closest(".next-table-header"), table]) {
      const next = node?.nextElementSibling;
      if (next?.matches(".next-table-body,.order-list") && top(next)) {
        scopes.push(next);
        break;
      }
    }
  }
  if (!scopes.length) {
    if (root === table) {
      for (let sibling = table.nextElementSibling; sibling; sibling = sibling.nextElementSibling) {
        if (sibling.matches(fixed)) continue;
        if (!sibling.matches("table,tbody,.order-card,.order-item,.next-table-row")) break;
        scopes.push(sibling);
      }
    }
    if (!scopes.length) scopes.push(root);
  }
  const find = selector => [...new Set(scopes.flatMap(scope =>
    [...(scope.matches(selector) ? [scope] : []), ...scope.querySelectorAll(selector)]))].filter(top);
  const bodies = find("tbody").filter(b => b.closest("table") !== table && b.rows.length);
  const groups = [];
  for (const body of bodies) {
    const owner = body.closest("table");
    if (owner?.tHead) {
      const clone = owner.tHead.rows;
      if (clone.length !== 1 || [...clone[0].cells].some(c => c.colSpan !== 1) ||
          JSON.stringify([...clone[0].cells].map(label)) !== JSON.stringify(names)) throw Error();
    }
    groups.push([...body.rows]);
  }
  for (const card of find(cardSelector)) {
    if (card.closest("table,tbody") || card.querySelector("table")) continue;
    if (card.matches("tr")) {
      groups.push([card]);
      continue;
    }
    const children = [...card.children];
    const cells = children.filter(c => c.matches('.next-table-cell,[role="cell"],[role="gridcell"],.order-cell'));
    if (!cells.length && card.querySelector(cardSelector)) continue;
    if (cells.length !== width || cells.length !== children.length ||
        cells.some((c,i) => (c.hasAttribute("aria-colindex") && Number(c.getAttribute("aria-colindex")) !== i+1) ||
          c.hasAttribute("aria-colspan") || c.hasAttribute("aria-rowspan"))) {
      diag.reason = "card_shape";
      throw Error();
    }
    groups.push([{cells}]);
  }
  // Never carry a rowspan into a different order card.
  if (groups.length > 1 && groups.some(group => group.some((r,i) =>
    [...r.cells].some(c => c.rowSpan > group.length-i)))) {
    diag.reason = "multiple_bodies";
    throw Error();
  }
  return groups.length ? groups.flat() : same;
}

// The print tool renders three separate, unclassified tables inside a shared wrapper.
// Bind only its distinctive layout. Never search arbitrary cells for an order number.
function printToolBody(table, names) {
  if (names.length !== 12 || names[2] !== "收件信息" || names[5] !== "合计" ||
      !/^(?:商品|宝贝)(?:信息|名称|详情|明细|规格|及规格|\/规格)?(?:\/(?:单价\/)?数量)?$/.test(names[6]) || privateHeader.test(names[6]) ||
      names[7] !== "付款时间" || names[8] !== "打印状态" || names[10] !== "订单号") return null;
  const tables = [...table.ownerDocument.querySelectorAll("table")];
  if (tables.length !== 3 || tables[0] !== table || tables[2].rows.length ||
      tables[1].tHead || tables[1].closest("td,th," + fixed)) return null;
  let wrapper = table.parentElement;
  for (let depth = 0; wrapper && depth < 5; depth++, wrapper = wrapper.parentElement) {
    if (wrapper.matches("body,html")) break;
    if (wrapper.contains(tables[1])) {
      const rows = [...tables[1].tBodies].flatMap(b => [...b.rows]);
      if (rows.length && rows.every(r => r.cells.length === 12 &&
          [...r.cells].every(c => c.rowSpan === 1 && c.colSpan === 1))) return rows;
      break;
    }
  }
  return null;
}

function tokens(cell, product = false) {
  if (cell.querySelector("table")) throw Error();
  const walker = cell.ownerDocument.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  const values = [];
  let node, lastSku;
  while ((node = walker.nextNode())) {
    if (product && node.parentElement.closest(
      "script,style,button,textarea,[hidden],.remark,.buyer-note,.custom-text,.promotion,.merchant-code"
    )) continue;
    let text = product ? node.nodeValue : node.nodeValue.normalize("NFKC").trim();
    if (product && node.parentElement.closest(".qty,.quantity,.item-quantity") &&
        /^[1-9]\d{0,2}件?$/.test(text.trim())) text = "数量:" + text.trim();
    if (!text.trim()) continue;
    const sku = product && node.parentElement.closest(".sku,.product-sku,.goods-sku,.specification");
    if (sku && sku === lastSku) values[values.length - 1] += text;
    else values.push(text);
    lastSku = sku;
    if (values.length > 48 || values.at(-1).length > 1024) throw Error();
  }
  return values;
}

// A dimension belongs to the product. Only a separate multiplier and integer,
// an explicit quantity label or a price followed by a multiplier can end an item.
function quantityAt(values, i) {
  const token = values[i].trim();
  const match = token.match(/^(?:(?:[¥￥]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?元)?\s*[x×*]|数量[:：]?)\s*([1-9]\d{0,2})件?$/i);
  if (match) return {qty:Number(match[1]), length:1};
  if (/^(?:[x×*]|数量[:：]?)$/i.test(token) && /^[1-9]\d{0,2}$/.test(values[i+1]?.trim()))
    return {qty:Number(values[i+1]), length:2};
  return null;
}

function printToolItem(values) {
  const fields = [];
  const counts = [];
  let merchant = false;
  for (let i = 0; i < values.length; i++) {
    const value = values[i].trim();
    const quantity = quantityAt(values, i);
    if (quantity) {
      counts.push(quantity.qty);
      i += quantity.length - 1;
      continue;
    }
    if (/^商家编码/.test(value)) merchant = true;
    if (merchant || /^(?:商品|规格|单价|包邮|促销|热卖|限时优惠|满减|领券|优惠券|新品|复制|[-—]+)$/.test(value) ||
        /^(?:[¥￥]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?元|\d+(?:\.\d+)?)$/.test(value)) continue;
    if (/^(?:商品名称|商品名|商品规格|规格|颜色分类)[:：]?$/.test(value)) continue;
    fields.push(values[i].replace(/^(?:商品名称|商品名|商品规格|规格)[:：]\s*/, ""));
  }
  const qty = counts.length === 1 ? counts[0] : null;
  const safe = value => !/定制|刻字|印字|印刷内容|自定义|文案|赠言|寄语|促销|优惠|包邮|满减|领券|[a-z0-9]\.(?:com|cn|net|org)\b/i.test(value) && spec(value);
  // A separate customization label makes the following free text untrusted too.
  if (fields.some(v => /^(?:买家留言|备注|定制文字|刻字|印字|自定义|印刷内容|寄语)[:：]?$/.test(v.trim())))
    return {sku:null, qty};
  const title = fields.length === 2 && safe(fields[0]);
  const variant = fields.at(-1);
  const dimension = /^\d+(?:\s*[×x*]\s*\d+){1,3}$/i.test(variant);
  let sku = null;
  if (title && (safe(variant) || dimension)) sku = spec(title + " " + variant) || spec(variant);
  else if (fields.length === 1 && /^(?:规格|颜色|尺码)[:：]|[0-9]|色|款/.test(variant))
    sku = safe(variant) || null;
  else if (fields.length === 2 && !title) sku = safe(variant) || null;
  return {sku, qty};
}

function printToolItems(cell) {
  // Prefer explicit item wrappers. Flat lists are split only at quantity boundaries.
  const selector = ".product-item,.goods-item,.sku-item,.item-info,li";
  const groups = [...cell.querySelectorAll(selector)].filter(el => !el.parentElement.closest(selector) ||
    !cell.contains(el.parentElement.closest(selector)));
  return (groups.length ? groups : [cell]).flatMap(group => {
    const values = tokens(group, true);
    // The SKU wrapper disambiguates split dimensions from an adjacent count.
    // Without a wrapper, only join parts with explicit measurement units.
    for (let i = 0; i + 2 < values.length; i++) {
      if (/\d(?:mm|cm)?$/i.test(values[i].trim()) && /^[×*x]$/i.test(values[i+1].trim()) &&
          /^\d+(?:mm|cm)$/i.test(values[i+2].trim())) {
        values.splice(i, 3, values.slice(i, i+3).join(""));
        i--;
      }
    }
    const items = [];
    let start = 0;
    for (let i = 0; i < values.length; i++) {
      const count = quantityAt(values, i);
      if (!count) continue;
      i += count.length - 1;
      items.push(printToolItem(values.slice(start, i + 1)));
      start = i + 1;
    }
    if (!items.length || (start < values.length && !/^商家编码/.test(values[start].trim()) &&
        values.slice(start).some(v => !/^[¥￥]|元$/.test(v))))
      items.push(printToolItem(values.slice(start)));
    return items;
  });
}

function expressState(values) {
  const labels = values.filter(v => v.includes("快递单"));
  if (labels.length !== 1) return "unknown";
  return new Map([["未打快递单","unprinted"],["已打快递单","printed"],["快递单未打","unprinted"],["快递单已打","printed"],
    ["快递单部分打印","partial"],["快递单已取号未打","issued"]]).get(labels[0]) || "unknown";
}

function tableParts(doc, diag) {
  const matches = [];
  const top = el => !el.closest("td,th," + fixed);
  const roots = new Set(doc.querySelectorAll(".next-table"));
  for (const header of doc.querySelectorAll(".next-table-header")) {
    if (!header.closest(".next-table")) roots.add(header.parentElement);
  }
  for (const table of doc.querySelectorAll("table")) {
    if (![...roots].some(root => root.contains(table)) && table.tHead) roots.add(table);
  }
  for (const root of roots) {
    if (!top(root)) continue;
    const own = selector => [...root.querySelectorAll(selector)].filter(el =>
      top(el) && (!el.closest(".next-table") || el.closest(".next-table") === root));
    for (const header of own("thead > tr")) {
      if (header.closest(".next-table-body") && own(".next-table-header thead").length) continue;
      if (header.closest("table").tHead.rows.length !== 1 ||
          [...header.cells].some(c => c.colSpan !== 1)) continue;
      const names = [...header.cells].map(cell => normalizeHeader(label(cell)));
      if (!names.some(n => /打印状态|面单状态|是否打印/.test(n)) ||
          !names.some(n => /订单号|订单编号|交易编号/.test(n))) continue;
      diag.reason = "columns";
      const map = columns(names);
      if (map.order == null || map.print == null) continue;
      const table = header.closest("table");
      const detached = printToolBody(table, names);
      const rows = detached || bodyRows(root, table, names, diag);
      matches.push({root, map, printTool:!!detached, width:names.length, rows, combined:/单价/.test(names[map.qty])});
    }
  }
  if (matches.length > 1) {
    diag.reason = "multiple_tables";
    throw Error();
  }
  return matches[0];
}
// Expand rowspans before reading any value. Reject shifted or merged columns.
function align(rows, width) {
  const grid = rows.map(() => Array(width).fill(null));
  rows.forEach((row, i) => {
    let j = 0;
    for (const cell of row.cells) {
      while (grid[i][j]) j++;
      if (j >= width || (cell.colSpan ?? 1) !== 1 || !(cell.rowSpan ?? 1) || i + (cell.rowSpan ?? 1) > rows.length) throw Error();
      for (let k = i; k < i + (cell.rowSpan ?? 1); k++) grid[k][j] = cell;
      j++;
    }
    if (grid[i].includes(null)) throw Error();
  });
  return grid;
}

// A full-width wrapper may contain a headerless subtable for one order.
// Never descend into a normal cell (in particular a recipient column).
function orderGrid(rows, width) {
  if (!rows.some(row => row.cells.length === 1 && row.cells[0].querySelector("table"))) {
    return align(rows, width);
  }
  return rows.flatMap(row => {
    if (row.cells.length !== 1 || row.cells[0].colSpan !== width) throw Error();
    const nested = row.cells[0].querySelectorAll("table");
    if (nested.length !== 1 || nested[0].tHead || !nested[0].rows.length ||
        nested[0].rows.length > 100) throw Error();
    return align([...nested[0].rows], width);
  });
}

const emptySelector = ".next-table-empty,.next-table-empty-content,.next-empty,.next-empty-description,.order-empty,.empty-state";
const emptyText = /^(?:暂无数据|暂无订单|无数据|暂无相关订单|暂无相关数据|没有相关订单)$/;
function displayed(el) {
  return el && el.getClientRects().length &&
    el.checkVisibility({visibilityProperty:true, opacityProperty:true});
}

function visibleLabel(el) {
  if (!displayed(el)) return "";
  const walker = el.ownerDocument.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (node.nodeValue.trim() && !displayed(node.parentElement)) return "";
  }
  return label(el);
}

function verifiedZero(root, cell, pager) {
  if (!displayed(pager) || pager.querySelector('.next-pagination-item,[aria-current="page"]')) return false;
  const total = pager.querySelector(".next-pagination-total") || pager;
  if (!/^共0(?:条|笔|个订单|单|项)(?:,?共0页)?$/.test(visibleLabel(total))) return false;
  // A hidden total, another count or detached body rows invalidate the zero proof.
  if (/共[1-9]\d*(?:条|笔|个订单|单|项|页)/.test(label(pager))) return false;
  const doc = root.ownerDocument;
  if ([...doc.querySelectorAll("tbody > tr," + cardSelector)].some(row =>
    !row.closest("thead," + fixed) && !row.contains(cell))) return false;
  const scope = root.parentElement || root;
  const markers = cell ? [cell] : [...scope.querySelectorAll(emptySelector)].filter(el =>
    !el.closest("td,th," + fixed) && (!el.closest(".next-table") || el.closest(".next-table") === root));
  return markers.some(el => emptyText.test(visibleLabel(el)));
}

function fusionReader(session = crypto.randomUUID()) {
  const ids = new Map();
  function alias(value) {
    if (!/^\d{5,30}$/.test(value)) throw Error();
    if (!ids.has(value)) ids.set(value, ids.size + 1);
    return ids.get(value);
  }
  const snapshot = state => ({filter:"fusion", session, state});
  return (doc, unstable = false, refreshing = false) => {
    const diag = {stage:"table", reason:"no_header",
      tablesCount:Math.min(999, doc.querySelectorAll("table").length),
      rowsCount:Math.min(9999, doc.querySelectorAll("tbody > tr").length)};
    const report = (state, reason = diag.reason) =>
      ({...snapshot(state), diagnostic:{...diag, reason, ...(diag.stage === "table" ? structure(doc) : {})}});
    try {
      if (unstable) return report("loading", "dom_busy");
      if (!diag.tablesCount) return report("loading", "no_table");
      const parts = tableParts(doc, diag);
      if (!parts) return report("incomplete");
      diag.rowsCount = Math.min(9999, parts.rows.length);
      const {rows, width, map, root} = parts;
      const cell = rows.length === 1 && rows[0].cells.length === 1 &&
        !rows[0].querySelector("table") ? rows[0].cells[0] : null;
      const scope = root.closest(".next-loading") || (root.matches("table") ? root.parentElement : root);
      if (root.closest('[aria-busy="true"]') ||
          [...scope.querySelectorAll('.next-loading-tip,.next-loading-indicator,[aria-busy="true"]')]
            .some(el => (!el.closest("td") || cell?.contains(el)) && displayed(el))) {
        return report("loading", "table_busy");
      }
      const pagers = doc.querySelectorAll(".next-pagination");
      if (!rows.length || cell) {
        if (cell) {
          const placeholder = rows[0].classList.contains("no-hover") || cell.colSpan === width ||
            cell.querySelector(emptySelector);
          const text = placeholder && label(cell);
          if (!placeholder || (text && !emptyText.test(text))) {
            diag.stage = "pagination";
            return report("incomplete", "single_cell");
          }
        }
        if (doc.readyState !== "complete") return report("loading", "no_rows");
        if (refreshing && pagers.length === 1 && verifiedZero(root, cell, pagers[0]))
          return snapshot("zero");
        if (!rows.length) return report("empty", "no_rows");
        diag.stage = "pagination";
        return report("empty", "empty_row");
      }
      diag.stage = "pagination";
      diag.reason = "invalid_pager";
      if (pagers.length > 1) return report("incomplete", "multiple_pagers");
      const pager = pagers.length && pagination(pagers[0]);
      if (!pager) return report("incomplete", "no_pager");
      if (rows.length > 100) return report("incomplete", "row_limit");
      const {page, size, total, pages} = pager;
      if (parts.printTool && Number.isSafeInteger(page) && page > 0 && page <= 100) {
        const items = rows.flatMap(row => {
          const cells = row.cells;
          const ids = tokens(cells[10]).filter(t => /^\d{5,30}$/.test(t));
          if (ids.length !== 1) throw Error();
          const order = alias(ids[0]);
          const printing = expressState(tokens(cells[8]));
          return printToolItems(cells[6]).map(item => ({order, printing, ...item}));
        });
        const count = new Set(items.map(item => item.order)).size;
        if (items.length > 100 || (pages !== null && (pages < page || (pages > 1 && count === total))) ||
            (Number.isFinite(total) && (total < count || total > 10000 ||
              (page > 1 && total === count)))) return report("incomplete");
        const result = {...snapshot("visible"), page, rows:items};
        if (Number.isSafeInteger(total)) result.total = total;
        return result;
      }
      const n = Math.ceil(total / size);
      if (![page,size,total,n].every(x => Number.isSafeInteger(x) && x > 0) ||
          page > n || n > 100 || size > 100 || (pages !== null && pages !== n)) return report("incomplete");
      const items = [];
      diag.stage = "rows";
      diag.reason = "row_shape";
      const grid = orderGrid(rows, width);
      if (grid.length > 100) return report("incomplete");
      for (const cells of grid) {
        diag.reason = "order_id";
        const get = key => label(cells[map[key]]);
        const order = alias(get("order").replace(/^订单号:?/, ""));
        diag.reason = "cell";
        const parcel = get("parcel");
        const status = get("status");
        const after = get("after");
        const logistics = get("logistics");
        const shipping = /已取号|[0-9]{6}/.test(logistics) ? logistics : get("waybill") || logistics;
        const qtyCell = cells[map.qty];
        const qtyNode = qtyCell?.querySelector(".qty,.quantity");
        const qtyText = label(qtyNode || qtyCell);
        const qty = parts.combined && !qtyNode && !/[×x*]/.test(qtyText) ? null : qtyText.match(/^(?:(?:[¥￥]?\d+(?:\.\d+)?)?[×x*])?(\d{1,3})件?$/);
        const date = key => get(key).match(/^(20\d\d-\d\d-\d\d)(?:\d\d:\d\d(?::\d\d)?)?$/)?.[1] || null;
        const product = cells[map.sku ?? map.product];
        const detail = product?.querySelector(".sku,.product-sku,.goods-sku,.specification");
        const variant = productText(detail || product);
        const title = map.product != null && map.sku != null && map.product !== map.sku ?
          productText(cells[map.product]) : "";
        items.push({
          order, parcel:/^\d{5,30}$/.test(parcel) ? alias(parcel) : null,
          sku:spec(title && variant ? title + " " + variant : title || variant), qty:Number(qty?.[1]) || null,
          printing:printing(get("print"), shipping),
          status:/^(已取消|交易关闭|已退款|退款中|自提|已发货|交易成功)$/.test(status) ? "skip" :
            /^(待发货|等待发货|等待卖家发货|买家已付款|未发货)$/.test(status) &&
            !/合单|拆单|已发货/.test(logistics) && /^(无|-|无售后)?$/.test(after) ? "pending" : "unknown",
          paid:date("paid"), due:date("due")
        });
      }
      return {...snapshot("orders"), page, size, total, pages:n, rows:items};
    } catch { return report("incomplete"); }
  };
}
if (typeof module !== "undefined") module.exports = {normalizeHeader, columns, spec, printing, align, printToolItem, pagination, expressState};
