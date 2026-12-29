(async () => {
  if (!await chrome.runtime.sendMessage("ready").catch(() => false)) return;
  let timer;
  const observer = new MutationObserver(check);
  const blocked = 'input[type=password],iframe[src*="login"],iframe[src*="captcha"],.nc-container,.qrcode-login,[role=alert],[data-block],#nocaptcha,.baxia-dialog';
  function finish(message) {
    observer.disconnect();
    clearTimeout(timer);
    if (message) chrome.runtime.sendMessage(message).catch(() => {});
  }
  function check() {
    if (document.querySelector(blocked)) return finish({alert:"error"});
    clearTimeout(timer);
    timer = setTimeout(() => {
      const path = route(location.origin + location.pathname, vocab.paths);
      if (!path) return;
      const schema = fingerprint(document, path, vocab);
      if (schema.rows.length || schema.headers.length || schema.tables.length) finish(schema);
    }, 500);
  }
  observer.observe(document.documentElement, {subtree:true, childList:true, attributes:true,
    attributeFilter:["class","role","type","data-block","src"]});
  check();
})();
