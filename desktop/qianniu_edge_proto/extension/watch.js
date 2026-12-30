function visibleGate(doc) {
  const selectors = {
    login: 'input[type=password],iframe[src^="https://login.taobao.com/"],[data-block="login"]',
    qr: '.qrcode-login,[data-block="qr"]',
    slider: '.nc-container,#nocaptcha,[data-block="slider"]',
    captcha: '.baxia-dialog,iframe[src^="https://captcha.taobao.com/"],[data-block="captcha"]',
    error: '[data-block="error"],[data-block="blocked"]'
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
  const route = () => !live || orderRoute(location.href);
  if (!route()) return;
  const ready = await chrome.runtime.sendMessage(live ? {
    ready:true, started:performance.timeOrigin, navigation:performance.getEntriesByType("navigation")[0]?.type
  } : "ready").catch(() => false);
  if (!ready) return;
  let refreshing = ready.refresh === true;
  const session = live && crypto.randomUUID();
  const read = live && fusionReader(session);
  // Continue observing real changes after a silent reload, even while backgrounded.
  const background = refreshing;
  let timer, deadline, last, waitingForRows = false, stopped = false;
  const observer = new MutationObserver(changed);
  function stop(alert) {
    if (stopped) return;
    stopped = true;
    observer.disconnect();
    clearTimeout(timer);
    clearTimeout(deadline);
    if (alert) chrome.runtime.sendMessage(live ? {alert, captured_at:Date.now()} : {alert}).catch(() => {});
  }
  function blocked() {
    if (stopped) return true;
    if (!route()) { stop(background ? "error" : null); return true; }
    const gate = visibleGate(document);
    if (gate) { stop(gate); return true; }
    return false;
  }
  function changed(records) {
    if (blocked()) return;
    // While waiting for data, unrelated animation attributes must not keep
    // postponing a pending read of newly inserted order rows.
    if (waitingForRows && timer && records?.every(record =>
      record.type === "attributes" && !record.target.closest(
        "table,.next-table,.next-table-body,.next-pagination,.order-card,.order-item,[role=row]"
      ))) return;
    clearTimeout(timer);
    if (live && !deadline) deadline = setTimeout(() => collect(true), 4000);
    timer = setTimeout(() => collect(false), live ? 500 : 150);
  }
  async function collect(unstable) {
    if (!unstable) timer = null;
    clearTimeout(deadline);
    deadline = null;
    if (blocked()) return;
    let page;
    try {
      if (live && document.hidden && !background) page = {filter:"fusion", session, state:"hidden"};
      else if (live) {
        if (refreshing && document.readyState !== "complete") return;
        page = read(document, unstable, background);
        // Apply the same spec-only guard immediately before crossing the extension boundary.
        for (const row of page.rows || []) row.sku = spec(row.sku);
      }
      else {
        const tables = document.querySelectorAll("table[data-fake-orders]");
        if (tables.length !== 1) return stop("error");
        page = readFakePage(tables[0]);
      }
    } catch { return stop("error"); }
    waitingForRows = page.diagnostic?.reason === "no_rows";
    if (refreshing && page.state === "loading") {
      last = null;
      return;
    }
    const signature = JSON.stringify(page);
    if (refreshing) {
      // Require two matching, quiet DOM reads after the document load event.
      if (last !== signature) {
        last = signature;
        timer = setTimeout(() => collect(false), 750);
        return;
      }
      refreshing = false;
      last = null;
    }
    if (signature === last) return;
    // Only the refresh mailbox accepts verified empty pages.
    if (!refreshing && page.state === "zero" && last) page.state = "empty";
    last = signature;
    if (live) page.captured_at = Date.now();
    if (!await chrome.runtime.sendMessage(page).catch(() => false)) stop();
  }
  if (refreshing) window.addEventListener("load", () => changed(), {once:true});
  if (live) document.addEventListener("visibilitychange", () => {
    if (document.hidden && !refreshing) collect(false);
    else changed();
  });
  observer.observe(document.documentElement, {subtree:true, childList:true, attributes:true, characterData:true});
  changed();
})();
