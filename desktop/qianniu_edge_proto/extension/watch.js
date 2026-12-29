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

(async () => {
  const live = location.origin === "https://qn.taobao.com";
  const route = () => !live || location.pathname.startsWith("/home.htm/qn-order");
  if (!route() || !await chrome.runtime.sendMessage("ready").catch(() => false)) return;
  const read = live && fusionReader();
  let timer, last, stopped = false;
  const observer = new MutationObserver(changed);
  function stop(alert) {
    if (stopped) return;
    stopped = true;
    observer.disconnect();
    clearTimeout(timer);
    if (alert) chrome.runtime.sendMessage({alert}).catch(() => {});
  }
  function blocked() {
    if (stopped) return true;
    if (!route()) { stop(); return true; }
    const gate = visibleGate(document);
    if (gate) { stop(gate); return true; }
    return false;
  }
  function changed() {
    if (blocked()) return;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (blocked()) return;
      let page;
      try {
        if (live) page = read(document);
        else {
          const tables = document.querySelectorAll("table[data-fake-orders]");
          if (tables.length !== 1) return stop("error");
          page = readFakePage(tables[0]);
        }
      } catch { return stop("error"); }
      const signature = JSON.stringify(page);
      if (signature === last) return;
      last = signature;
      if (!await chrome.runtime.sendMessage(page).catch(() => false)) stop();
    }, live ? 500 : 150);
  }
  observer.observe(document.documentElement, {subtree:true, childList:true, attributes:true, characterData:true});
  changed();
})();
