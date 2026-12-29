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

function fingerprint(doc, path, vocab) {
  const mask = (value, choices) => choices.includes(value) ? value : "<masked>";
  const take = (items, fn) => Array.from(items).slice(0, 12).map(fn);
  const describe = el => ({
    classes: take(el.classList, name => mask(name, vocab.classes)),
    data: take(el.getAttributeNames().filter(name => name.startsWith("data-")),
               name => mask(name, vocab.data))
  });
  const result = {path: new URL(path).pathname};
  function nodes(selector, fn) {
    try {
      return take(doc.querySelectorAll(selector), fn);
    } catch (error) {
      result.error ??= safeError(error);
      return [];
    }
  }
  // No cell, title, attribute value, HTML or subtree serialization.
  function label(el, choices) {
    if (el.childNodes.length !== 1 || el.firstChild.nodeType !== 3) return "<masked>";
    const value = el.firstChild.nodeValue.trim();
    if (choices === vocab.pagers) {
      return mask(value.replace(/\s/g, "").replace(/[0-9]+/g, "#"), choices);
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
    headers: nodes('th,[role="columnheader"],th span,.next-table-header-inner', el => label(el, vocab.headers)),
    pagination: nodes('.next-pagination,.ant-pagination,.pagination,[class*="pagination"]', describe),
    totals: nodes('.next-pagination-total,.ant-pagination-total-text,.total,[class*="pagination"] span', el => label(el, vocab.pagers)),
    badges: nodes('.status,.badge,.next-tag,.ant-tag,.order-status,[class*="order-status"]', el => label(el, vocab.badges))
  });
}
if (typeof module !== "undefined") module.exports = {route, fingerprint, visibleGate, safeError};
