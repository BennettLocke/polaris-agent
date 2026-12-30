importScripts("route.js");
const storage = chrome.storage.local;
storage.setAccessLevel({accessLevel: "TRUSTED_CONTEXTS"});

// Only the loopback mailbox is polled. The alarm re-arms a suspended MV3 worker.
const session = chrome.storage.session;
async function bridge(auth, body) {
  const response = await fetch("http://127.0.0.1:18716/refresh", {
    method:"POST", redirect:"error", credentials:"omit", signal:AbortSignal.timeout(5500),
    headers:{"Content-Type":"application/json", Authorization:"Bearer " + auth.token},
    body:JSON.stringify(body)
  });
  if (!response.ok) throw Error();
  return response.json();
}

async function targets() {
  const tabs = await chrome.tabs.query({url:"https://qn.taobao.com/*"});
  return tabs.filter(tab => tab.url && orderRoute(tab.url));
}

async function finish(auth, command, state, page) {
  await session.remove("pending");
  if (["login","qr","slider","captcha","error"].includes(state)) await storage.set({stopped:true});
  await bridge(auth, {command, state, page});
  return state === "stable";
}

async function begin(auth, command) {
  if (auth.stopped) return finish(auth, command, "stopped");
  const tabs = await targets();
  if (tabs.length !== 1) return finish(auth, command, tabs.length ? "multiple" : "missing");
  const tab = tabs[0];
  if (tab.pendingUrl) return finish(auth, command, "error");
  const started = Date.now();
  if (started - auth.lastReload < 60000) return finish(auth, command, "cooldown");
  await storage.set({lastReload:started});
  await session.set({pending:{command, started, tab:tab.id, discarded:tab.discarded}});
  if (Date.now() >= started + 28000) return;
  try {
    await chrome.tabs.reload(tab.id);
  } catch {
    return finish(auth, command, "error");
  }
}

async function poll() {
  const auth = await storage.get(null);
  if (auth.port !== 18716 || !auth.token) return;
  const {pending} = await session.get("pending");
  if (pending && Date.now() < pending.started + 28000) return;
  if (pending) await session.remove("pending");
  const command = await bridge(auth, {});
  if (/^[0-9a-f]{32}$/.test(command.refresh_nonce) && Number.isSafeInteger(command.requested_at))
    await begin(auth, command);
}

async function capture(auth, pending, message, sender) {
  const {command, tab, started, discarded} = pending;
  // A late security gate must still latch even when the server deadline has passed.
  if (message.alert) return finish(auth, command, message.alert);
  if (Date.now() >= started + 28000) return false;
  if (sender.tab?.id !== tab) return finish(auth, command, "multiple");
  if (message.ready) {
    if (!Number.isFinite(message.started) || message.started < started || !sender.documentId ||
        (message.navigation !== "reload" && !discarded)) return false;
    await session.set({pending:{...pending, documentId:sender.documentId}});
    return {refresh:true};
  }
  if (!pending.documentId || sender.documentId !== pending.documentId) return false;
  const tabs = await targets();
  if (tabs.length !== 1) return finish(auth, command, tabs.length ? "multiple" : "missing");
  if (tabs[0].id !== tab || tabs[0].pendingUrl) return finish(auth, command, "error");
  // Only a fresh observation of this reload may settle an unverified empty table.
  if (message.state === "empty" && (message.filter !== "fusion" ||
      !Number.isSafeInteger(message.captured_at) || message.captured_at <= started)) return false;
  if (["empty","incomplete"].includes(message.state)) return finish(auth, command, message.state);
  if (!["orders","visible","zero"].includes(message.state) || message.captured_at <= started)
    return finish(auth, command, "error");
  await session.set({observed:tab});
  return finish(auth, command, "stable", message);
}

async function handle(message, sender) {
  const {port, token, stopped} = await storage.get(null);
  if (sender.url === chrome.runtime.getURL("options.html")) {
    if (!Number.isInteger(message.port) || message.port < 1 || message.port > 65535 ||
        !/^[a-f0-9]{64}$/.test(message.token) || (stopped && message.token === token)) return false;
    await session.remove(["pending", "observed"]);
    await storage.set({port: message.port, token: message.token, stopped: false});
    return true;
  }
  const base = "http://127.0.0.1:" + port;
  const live = orderRoute(sender.url);
  const fake = [1,2].some(i => sender.url === base + "/fake/page" + i + ".html");
  if (!token || stopped || (!live && !fake)) return false;
  if (live) {
    const {pending} = await session.get("pending");
    if (pending) return capture({token}, pending, message, sender);
    if (message.ready) return true;
  }
  if (message !== "ready" && !message.alert && live !== (message.filter === "fusion")) return false;
  if (message === "ready") return true;
  return forward(base, token, message);
}

async function forward(base, token, message) {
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

function serialize(action) {
  queue = queue.then(action).catch(() => false);
}
function inspect(id, url) {
  serialize(async () => {
    const {pending, observed} = await session.get(["pending", "observed"]);
    if ((pending ? pending.tab : observed) !== id || (url && orderRoute(url))) return;
    let reason = "missing";
    if (url) {
      const host = new URL(url).hostname;
      reason = host === "login.taobao.com" ? "login" :
        /^(captcha|sec|pass)\.taobao\.com$/.test(host) ? "captcha" : "error";
    }
    await session.remove("observed");
    if (pending) await finish(await storage.get(null), pending.command, reason);
    else {
      const {port, token, stopped} = await storage.get(null);
      if (token && !stopped) await forward("http://127.0.0.1:" + port, token,
        {alert:reason === "missing" ? "error" : reason, captured_at:Date.now()});
    }
  });
}
chrome.tabs.onRemoved.addListener(id => inspect(id));
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url) inspect(id, change.url);
});
let timer, polling = false;
function wake() {
  clearTimeout(timer);
  timer = setTimeout(wake, 3500);
  if (polling) return;
  polling = true;
  serialize(async () => {
    try { await poll(); } finally { polling = false; }
  });
}
chrome.alarms.onAlarm.addListener(wake);
chrome.runtime.onStartup.addListener(wake);
chrome.alarms.create("loopback", {periodInMinutes:0.5});
wake();
