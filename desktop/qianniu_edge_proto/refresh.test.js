const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const route = require("./extension/route.js");
const url = "https://qn.taobao.com/home.htm/qn-order/unshipped";

async function setup(tabs, stopped=false) {
  const calls = [], results = [], listeners = {};
  const event = key => ({addListener(fn) {listeners[key] = fn;}});
  function store(values) {
    return {
      get:async () => ({...values}), set:async data => Object.assign(values, data),
      remove:async key => delete values[key], setAccessLevel() {}
    };
  }
  const local = store({port:18716, token:"fake", stopped}), session = store({});
  const commands = [];
  const context = vm.createContext({
    URL, AbortSignal, importScripts(){}, orderRoute:route, setTimeout(){}, clearTimeout(){},
    chrome:{
      runtime:{getURL:name=>"chrome-extension://test/"+name, onMessage:event("message"), onStartup:event("startup")},
      alarms:{create(){}, onAlarm:event("alarm")},
      storage:{local, session},
      tabs:{query:async()=>tabs, reload:async id=>calls.push(id), onUpdated:event("updated"), onRemoved:event("removed")}
    },
    async fetch(endpoint, options) {
      assert.equal(endpoint, "http://127.0.0.1:18716/refresh");
      const body = JSON.parse(options.body);
      if (body.command) results.push(body);
      return {ok:true, json:async()=>commands.shift() || {}};
    }
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,"extension/worker.js"),"utf8"),context);
  const flush = () => vm.runInContext("queue",context);
  await flush();
  const pull = async (skew=0) => {
    commands.push({refresh_nonce:"a".repeat(32), requested_at:Date.now()-10-skew});
    listeners.alarm();
    await flush();
  };
  const send = (message, documentId="new") => new Promise(resolve =>
    listeners.message(message, {url,tab:{id:7}, documentId}, resolve));
  return {calls, results, pull, send, listeners, flush, local};
}

test("wake without demand does nothing, discarded target reloads once and only new document can report", async () => {
  const x = await setup([{url,id:7,active:false,discarded:true}]);
  assert.deepEqual(x.calls, []);
  await x.pull();
  x.listeners.startup();
  await x.flush();
  assert.deepEqual(x.calls,[7]);
  assert.equal(await x.send({ready:true, started:1, navigation:"reload"},"old"), false);
  assert.equal((await x.send({ready:true, started:Date.now(), navigation:"navigate"})).refresh,true);
  const page = {state:"orders",filter:"fusion",captured_at:Date.now()+2};
  assert.equal(await x.send(page,"old"),false);
  assert.equal(x.results.length,0);
  assert.equal(await x.send(page),true);
  assert.equal(x.results[0].state,"stable");
  await x.pull();
  assert.equal(x.results[1].state,"cooldown");
  assert.deepEqual(x.calls,[7]);
});

test("missing, multiple, pending navigation and stopped state cannot reload", async () => {
  for (const [tabs, reason] of [[[], "missing"], [[{url},{url}], "multiple"],
    [[{url,pendingUrl:url}], "error"], [[{url}], "stopped"], [[{url:url.replace("qn-order","qn-orders")}],"missing"]]) {
    const x = await setup(tabs, reason==="stopped");
    await x.pull();
    assert.deepEqual(x.calls,[]);
    assert.equal(x.results[0].state,reason);
  }
});

test("login redirect, slider, captcha and error latch stop across later commands", async () => {
  for (const state of ["login","slider","captcha","error","qr"]) {
    const x = await setup([{url,id:7}]);
    await x.pull();
    if (state==="login") x.listeners.updated(7,{url:"https://login.taobao.com/"});
    else await x.send({alert:state});
    await x.flush();
    assert.equal(x.results[0].state,state);
    assert.equal((await x.local.get()).stopped,true);
    await x.pull();
    assert.equal(x.results[1].state,"stopped");
    assert.deepEqual(x.calls,[7]);
  }
});

test("only local start gates reload and capture under B clock skew", async () => {
  for (const skew of [-57000,-3000,3000,57000]) {
    const x = await setup([{url,id:7}]);
    await x.pull(skew);
    assert.deepEqual(x.calls,[7]);
    const started = (await x.local.get()).lastReload;
    assert.equal(await x.send({ready:true, started:started-1, navigation:"reload"}), false);
    assert.equal((await x.send({ready:true, started, navigation:"reload"})).refresh,true);
    assert.equal(await x.send({filter:"fusion",state:"orders",captured_at:started+1}),true);
    assert.equal(x.results[0].state,"stable");
  }
});

test("hidden background refresh ignores visibility churn but reports changes and stops on gates", async () => {
  const sent = [], events = {};
  let tick, qty = 1, gate = false;
  const document = {
    hidden:true, readyState:"complete",
    querySelectorAll:s => gate && s.includes("captcha.taobao") ?
      [{getClientRects:()=>[1],checkVisibility:()=>true}] : [],
    addEventListener:(name, fn)=>events[name]=fn
  };
  const context = {
    document, location:new URL(url), orderRoute:route, performance, crypto:require("node:crypto"),
    MutationObserver:class {observe(){} disconnect(){}}, window:{addEventListener(){}},
    setTimeout(fn,ms){if(ms<4000) tick=fn;return 1;}, clearTimeout(){},
    fusionReader:session=>()=>({session, filter:"fusion",state:"visible",rows:[{qty,sku:"茶盒"}]}),
    spec:s=>s, chrome:{runtime:{async sendMessage(m){
      if(m.ready) return {refresh:true};
      sent.push(m);
      return true;
    }}}
  };
  await vm.runInNewContext(fs.readFileSync(path.join(__dirname,"extension/watch.js"),"utf8"),context);
  await tick();
  await tick();
  events.visibilitychange();
  assert.deepEqual(sent.map(s=>s.state), ["visible"]);
  qty++;
  events.visibilitychange();
  assert.equal(sent[1].rows[0].qty,2);
  gate = true;
  events.visibilitychange();
  assert.equal(sent[2].alert,"captcha");
});

test("empty settles only the current refresh and never sends a stable snapshot", async () => {
  const x = await setup([{url,id:7}]);
  await x.pull();
  const started = (await x.local.get()).lastReload;
  await x.send({ready:true, started, navigation:"reload"});
  const page = {filter:"fusion", state:"empty", captured_at:started+1};
  await x.send(page, "old");
  await x.send({...page, captured_at:started});
  await x.send({...page, captured_at:undefined});
  assert.equal(x.results.length,0);
  await x.send(page);
  assert.equal(x.results.length,1);
  assert.equal(x.results[0].state,"empty");
  assert.equal(x.results[0].page,undefined);
});

test("quiet empty refresh waits six seconds and restarts after a loading signal", async () => {
  let now = 0, state = "empty", mutate;
  const sent = [], timers = new Map();
  const context = {
    document:{readyState:"complete",querySelectorAll:()=>[],addEventListener(){}},
    location:new URL(url), orderRoute:route, performance:{now:()=>now,getEntriesByType:()=>[]},
    crypto:require("node:crypto"), window:{addEventListener(){}},
    MutationObserver:class {constructor(fn){mutate=fn;} observe(){} disconnect(){}},
    setTimeout(fn,ms){timers.set(fn,now+ms);return fn;}, clearTimeout(fn){timers.delete(fn);},
    fusionReader:session=>()=>({session,filter:"fusion",state}),
    chrome:{runtime:{async sendMessage(m){
      if(m.ready) return {refresh:true};
      sent.push([m.state,now]);
      return true;
    }}}
  };
  async function advance(to) {
    while (timers.size) {
      const [fn,at] = [...timers].sort((a,b)=>a[1]-b[1])[0];
      if (at > to) break;
      timers.delete(fn);
      now = at;
      await fn();
    }
    now = to;
  }
  await vm.runInNewContext(fs.readFileSync(path.join(__dirname,"extension/watch.js"),"utf8"),context);
  await advance(5000);
  assert.deepEqual(sent,[]);
  state = "loading";
  mutate();
  await advance(6000);
  state = "empty";
  mutate();
  await advance(12000);
  assert.deepEqual(sent,[]);
  await advance(14000);
  assert.equal(sent.length,1);
  assert.equal(sent[0][0],"empty");
});
