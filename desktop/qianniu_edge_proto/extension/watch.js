(async () => {
  // Live selector mapping and real-site authorization are intentionally absent.
  if (location.hostname !== "127.0.0.1" || !await chrome.runtime.sendMessage("ready")) return;
  const gates = {
    login: '[data-block="login"],input[type="password"],iframe[src*="login"]',
    qr: '[data-block="qr"],.qrcode-login',
    slider: '[data-block="slider"],.nc-container',
    captcha: '[data-block="captcha"],iframe[src*="captcha"]',
    error: '[data-block],[role="alert"]'
  };
  let timer, last, stopped = false;
  const observer = new MutationObserver(changed);
  function stop(alert) {
    if (stopped) return;
    stopped = true;
    observer.disconnect();
    clearTimeout(timer);
    if (alert) chrome.runtime.sendMessage({alert}).catch(() => {});
  }
  function changed() {
    for (const [alert, selector] of Object.entries(gates)) {
      if (document.querySelector(selector)) return stop(alert);
    }
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const tables = document.querySelectorAll("table[data-fake-orders]");
      if (tables.length !== 1) return stop("error");
      let page;
      try { page = readFakePage(tables[0]); } catch { return stop("error"); }
      const signature = JSON.stringify(page);
      if (signature === last) return;
      last = signature;
      if (!await chrome.runtime.sendMessage(page).catch(() => false)) stop();
    }, 150);
  }
  observer.observe(document.documentElement, {subtree:true, childList:true, attributes:true});
  changed();
})();
