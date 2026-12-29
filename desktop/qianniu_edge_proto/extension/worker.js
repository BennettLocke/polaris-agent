const storage = chrome.storage.local;
storage.setAccessLevel({accessLevel: "TRUSTED_CONTEXTS"});

async function handle(message, sender) {
  const {port, token, stopped} = await storage.get(null);
  if (sender.url === chrome.runtime.getURL("options.html")) {
    if (!Number.isInteger(message.port) || message.port < 1 || message.port > 65535 ||
        !/^[a-f0-9]{64}$/.test(message.token) || (stopped && message.token === token)) return false;
    await storage.set({port: message.port, token: message.token, stopped: false});
    return true;
  }
  const base = "http://127.0.0.1:" + port;
  const live = sender.url?.startsWith("https://qn.taobao.com/home.htm/qn-order");
  const fake = [1,2].some(i => sender.url === base + "/fake/page" + i + ".html");
  if (!token || stopped || (!live && !fake)) return false;
  if (message !== "ready" && !message.alert && live !== (message.filter === "fusion")) return false;
  if (message === "ready") return true;
  if (message.alert) await storage.set({stopped: true});
  const response = await fetch(base + "/snapshot", {
    method: "POST", redirect: "error", credentials: "omit", signal: AbortSignal.timeout(3000),
    headers: {"Content-Type": "application/json", Authorization: "Bearer " + token},
    body: JSON.stringify(message)
  });
  return response.ok || (!message.alert && response.status === 409);
}

// Serialize the persistent stop transition across tabs.
let queue = Promise.resolve();
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  queue = queue.then(() => handle(message, sender)).catch(() => false);
  queue.then(reply);
  return true;
});
