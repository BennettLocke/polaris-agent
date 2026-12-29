// Only constants from the shared vocabulary can cross the isolated-world boundary.
function route(url, paths) {
  const {origin, pathname} = new URL(url);
  return paths.find(prefix => origin + pathname === prefix ||
    (origin + pathname).startsWith(prefix + "/"));
}

function visibleGate(doc) {
  const selectors = {
    login: 'input[type=password],iframe[src^="https://login.taobao.com/"],[data-block="login"]',
    qr: '.qrcode-login,[data-block="qr"]',
    slider: '.nc-container,#nocaptcha,[data-block="slider"]',
    captcha: '.baxia-dialog,iframe[src^="https://captcha.taobao.com/"],[data-block="captcha"]',
    error: '[data-block="error"]'
  };
  for (const [reason, selector] of Object.entries(selectors)) {
    for (const el of doc.querySelectorAll(selector)) {
      if (el.getClientRects().length && el.checkVisibility({visibilityProperty:true, opacityProperty:true})) {
        return reason;
      }
    }
  }
  return null;
}

function safeError(error) {
  const names = ["TypeError", "ReferenceError", "RangeError", "SyntaxError", "SecurityError"];
  const name = names.includes(error?.name) ? error.name : "Error";
  const frame = String(error?.stack || "").match(/\n\s+at [^\n]*chrome-extension:\/\/[a-p]{32}\/(schema|watch)\.js:(\d{1,4}):\d+/);
  return {name, file: frame ? frame[1] : "unknown", line: frame ? Number(frame[2]) : 0};
}

// Permit UI words in kebab, snake, BEM and camel case, never arbitrary account strings.
function structural(value, data, vocab) {
  if (!/^[a-zA-Z_-][a-zA-Z0-9_-]{1,60}$/.test(value) || /\d{5}|[a-f0-9]{12}/i.test(value)) return false;
  if (data && !value.startsWith("data-")) return false;
  const name = data ? value.slice(5) : value;
  const words = name.replace(/([a-z])([A-Z])/g, "$1-$2").toLowerCase().split(/[-_]+/).filter(Boolean);
  return words.length > 0 && words.every(word => vocab.uiWords.includes(word));
}

// Inspect bounded text nodes in place. Never serialize cell contents or attribute values.
function eachText(el, visit) {
  let budget = 80;
  function walk(node, depth) {
    if (depth > 8 || !budget) return;
    for (const child of node.childNodes) {
      if (!budget) break;
      budget--;
      if (child.nodeType === 3) visit(child.nodeValue);
      else if (child.nodeType === 1 && !child.matches("script,style,input,textarea,select,iframe")) {
        walk(child, depth + 1);
      }
    }
  }
  walk(el, 0);
}

function rowShape(doc, vocab) {
  if (!doc.querySelector) return null;
  const row = doc.querySelector('tbody > tr:has(> td),[role="row"]:has(> [role="gridcell"]),.next-table-row:not(thead *),.order-item');
  if (!row) return null;
  let cells = row.querySelectorAll(':scope > td,:scope > [role="gridcell"],:scope > [role="cell"],:scope > .next-table-cell');
  if (!cells.length) cells = row.children;
  if (!cells.length || cells.length > 64) return null;
  return {count:cells.length, columns:Array.from(cells, cell => {
    const classes = new Set(), badges = new Set();
    let quantity = false;
    for (const child of cell.children) {
      for (const name of child.classList) {
        if (structural(name, false, vocab)) classes.add(name);
        if (classes.size === 4) break;
      }
      if (classes.size === 4) break;
    }
    eachText(cell, text => {
      const token = text.replace(/\s/g, "");
      if (badges.size < 8 && vocab.badges.includes(token)) badges.add(token);
      if (/×[0-9]{1,4}(?![0-9])|^[xX*][0-9]{1,4}$/.test(token)) quantity = true;
    });
    return {classes:[...classes], badges:[...badges], quantity};
  })};
}

function fingerprint(doc, path, vocab) {
  const mask = (value, choices) => choices.includes(value) ? value : "<masked>";
  const take = (items, fn) => Array.from(items).slice(0, 12).map(fn);
  const names = (items, data) => Array.from(items).slice(0, 4)
    .map(name => structural(name, data, vocab) ? name : "<masked>");
  const describe = el => ({
    classes: names(el.classList, false),
    data: names(el.getAttributeNames().filter(name => name.startsWith("data-")), true)
  });
  const result = {path: new URL(path).pathname, rowShape:null};
  try { result.rowShape = rowShape(doc, vocab); }
  catch (error) { result.error = safeError(error); }
  function nodes(selector, fn) {
    try {
      return take(doc.querySelectorAll(selector), fn);
    } catch (error) {
      result.error ??= safeError(error);
      return [];
    }
  }
  function label(el, choices) {
    let value = "";
    if (el.childNodes.length === 1 && el.firstChild?.nodeType === 3) {
      value = el.firstChild.nodeValue;
    } else {
      eachText(el, text => { if (value.length <= 128) value += text; });
    }
    value = value.replace(/\s/g, "");
    if (choices === vocab.pagers) return mask(value.replace(/[0-9]+/g, "#"), choices);
    if (choices === vocab.headers) {
      if (value.length > 16 || /[0-9]{5}/.test(value)) return "<masked>";
      return value.split(/[、|／/·]/).every(part => choices.includes(part)) ? value : "<masked>";
    }
    return mask(value, choices);
  }
  return Object.assign(result, {
    containers: nodes('body > div,main,[role="main"],#app,#root,.layout,.container', describe),
    frames: nodes('iframe,frame', el => ({
      ...describe(el),
      parent: el.parentElement ? describe(el.parentElement) : null,
      srcdoc: el.hasAttribute("srcdoc"), sandbox: el.hasAttribute("sandbox")
    })),
    tables: nodes('table,[role="table"],[role="grid"],.next-table,.ant-table,.order-list,[class*="order-list"]', describe),
    rows: nodes('tbody tr,[role="row"],.next-table-row,.ant-table-row,.order-item,[class*="order-item"]', describe),
    headers: nodes('th,[role="columnheader"],thead .next-table-header-inner:not(th *)', el => label(el, vocab.headers)),
    pagination: nodes('.next-pagination,.ant-pagination,.pagination,[class*="pagination"]', describe),
    totals: nodes('.next-pagination-total,.ant-pagination-total-text,.total,[class*="pagination"] span', el => label(el, vocab.pagers)),
    badges: nodes('.status,.badge,.next-tag,.ant-tag,.order-status,[class*="order-status"]', el => label(el, vocab.badges))
  });
}
if (typeof module !== "undefined") module.exports = {route, fingerprint, visibleGate, safeError, structural};
