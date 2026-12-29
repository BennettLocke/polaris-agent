(async () => {
  if (!await chrome.runtime.sendMessage("ready").catch(() => false)) return;
  const path = route(location.origin + location.pathname, vocab.paths);
  if (!path) return;
  let observer, timer, deadline, done = false;
  function finish(message) {
    if (done) return;
    done = true;
    observer?.disconnect();
    clearTimeout(timer);
    clearTimeout(deadline);
    if (message) chrome.runtime.sendMessage(message).catch(() => {});
  }
  function check(collect = false) {
    if (done) return;
    try {
      if (route(location.origin + location.pathname, vocab.paths) !== path) return finish();
      const gate = visibleGate(document);
      if (gate) return finish({path: new URL(path).pathname, alert: gate});
      if (collect) {
        const schema = fingerprint(document, path, vocab);
        if (collect === "deadline" || schema.rows.length || schema.headers.length || schema.error) {
          return finish(schema);
        }
      } else {
        clearTimeout(timer);
        timer = setTimeout(() => check(true), 500);
      }
    } catch (error) {
      finish({path: new URL(path).pathname, error: safeError(error)});
    }
  }
  try {
    observer = new MutationObserver(() => check());
    observer.observe(document.documentElement, {subtree:true, childList:true, attributes:true,
      attributeFilter:["class","role","type","data-block","src","hidden","style"]});
    deadline = setTimeout(() => check("deadline"), 4000);
    check();
  } catch (error) {
    finish({path: new URL(path).pathname, error: safeError(error)});
  }
})();
