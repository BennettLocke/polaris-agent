importScripts("config.js", "vocab.js", "schema.js");
let sent = false;
async function handle(message, sender) {
  const path = sender.url && route(sender.url, vocab.paths);
  if (!path || sender.frameId !== 0 || (await chrome.storage.local.get("done")).done === run || sent) return false;
  if (message === "ready") return true;
  if (!message.alert && new URL(path).pathname !== message.path) return false;
  sent = true;
  await chrome.storage.local.set({done: run});
  const result = await fetch("http://127.0.0.1:" + port + "/snapshot", {
    method:"POST", credentials:"omit", redirect:"error", signal:AbortSignal.timeout(3000),
    headers:{"Authorization":"Bearer " + pairing, "Content-Type":"application/json"},
    body:JSON.stringify(message)
  });
  return result.ok;
}
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  handle(message, sender).then(reply).catch(() => reply(false));
  return true;
});
