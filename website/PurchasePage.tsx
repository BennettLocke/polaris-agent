import { useEffect, useState } from "react";
import { PackagePlus, RefreshCw, Users, ClipboardList, Pause, Play, Check } from "lucide-react";
import Parallel, { type Pilot } from "./PurchaseParallel";
import "./purchase.css";

type Room = {
  name: string;
  room: number;
  enabled: boolean;
  role: string;
  vendors: number[];
  staff: string[];
  format: string;
  priority: number;
};
type Part = { id: string; room: number; vendor: number; text: string; ref: string; kind: string };
type Job = {
  id: string;
  batch: string;
  ord: string;
  rev: number;
  created: number;
  updated: number;
  until: number;
  state: string;
  data: Part;
  reason: string;
};
type Rules = {sent:boolean; posted:boolean; issue:boolean; style:string; revision:number};
type Fault={id:string;revision:number;created:number;updated:number;reason:string;state:string;ref:string;
  title:string;color:string;qty:string;warehouse:string;vendor:number;delivery:string;retry:boolean;jobState:string;demo:boolean};
type Center = {cases:Fault[];openCount:number;faultTypes:string[];group:string; rules: Rules;
  trial:{manual?:string;count?:number;gap?:number;room?:string;ref?:string;until?:number};
  errors:{ref:string;reason:string;created:number}[]};
type Proof = {room:string;supplier:string;internal:string;token:string};
type Data = {
  duty:Shift;
  discovery:Directory25;
  center: Center;
  parallel: Pilot;
  rooms: Room[];
  vendors: Record<number, string>;
  base: number;
  paused: boolean;
  now: number;
  device: { at?: number; version?: string };
  jobs: Job[];
};
type Order = {
  order: string;
  stamp: string;
  rev: number;
  lines: {
    title: string;
    color: string;
    vendor: number;
    code: string;
    unit: string;
    qty: string;
    id: number;
  }[];
};
type Plan = { parts: Part[]; token: string };
const states: Record<string, string> = {
  located:"定位成功", lookup_failed:"定位失败",
  queued: "等待发送",
  reserved: "核对输入",
  submitted: "提交待回读",
  confirmed: "B 已回读",
  review: "需要核对",
  verified: "人工确认已发",
  unsent: "人工确认未发",
  cancelled: "已取消",
  expired: "已过期",
};
const stamp = (s: number) => new Date(s * 1000).toLocaleString("zh-CN", { hour12: false });
const tabs = ["通知记录", "新建通知", "群管理", "进货模板", "进货对照", "测试日报", "群权限", "内部通知", "手动测试", "异常处理", "值班管理", "群聊监控"];
async function request<T>(body?: object): Promise<T> {
  const payload = body ? JSON.stringify(body) : undefined;
  if (payload && new TextEncoder().encode(payload).length > 8050) throw Error("选择过多，请精简后重试");
  const r = await fetch("/api/polaris/purchase", {
    method: body ? "POST" : "GET",
    body: payload,
    headers: { "Content-Type": "application/json", "X-Polaris-Admin": "1" },
    credentials: "same-origin",
    cache: "no-store",
    signal: AbortSignal.timeout(12000),
  });
  const v = await r.json().catch(() => null);
  if (!r.ok || !v) throw Error(v?.error || "无法核实操作结果，请刷新通知记录。");
  return v;
}
export default function PurchasePage({ visible }: { visible: boolean }) {
  const [data, set] = useState<Data>(),
    [rooms, edit] = useState<Room[]>([]),
    [base, revision] = useState(0),
    [dirty, touch] = useState(false);
  const [tab, view] = useState(0),
    [busy, wait] = useState(false),
    [error, warn] = useState(""),
    [note, say] = useState("");
  const [search, find] = useState(""),
    [filter, select] = useState("全部"),
    [number, write] = useState(""),
    [kind, choose] = useState("进货");
  const [src, source] = useState<Order>(),
    [values, change] = useState<Record<number, string>>({}),
    [plan, preview] = useState<Plan>();
  const [confirm, ask] = useState<{ label: string; body: object } | null>(null);
  const jobs = data?.jobs || [],
    online = data && data.device.at && data.now - data.device.at < 22;
  const queue = jobs.filter((j) => ["queued", "reserved", "submitted"].includes(j.state)).length;
  const open = jobs.filter((j) => j.state === "review").length;
  const vendor = (id: number) => (id === 0 ? "内部通知" : id < 0 ? "测试厂家 " + -id : data?.vendors[id] || "未绑定厂家");
  const dest = (id: number) =>
    data?.rooms.find((r) => r.enabled && r.role !== "只读" && (id === -r.room || r.vendors.includes(id)))
      ?.name || "请先绑定";
  async function load(reset = false) {
    const d = await request<Data>();
    set(d);
    if (reset || !dirty) {
      edit(d.rooms);
      revision(d.base);
      touch(false);
    }
  }
  async function run(task: () => Promise<void>) {
    if (busy) return;
    wait(true);
    warn("");
    say("");
    try {
      await task();
    } catch (e) {
      warn(e instanceof Error ? e.message : "请核对网络及通知记录");
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    if (!visible || busy) return;
    let live = true;
    const refresh = () =>
      void request<Data>()
        .then((d) => {
          if (live) {
            set(d);
            if (!dirty) {
              edit(d.rooms);
              revision(d.base);
            }
          }
        })
        .catch(() => {
          if (live) warn("连接中断，请刷新后再确认。");
        });
    refresh();
    const id = window.setInterval(refresh, 8000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [visible, busy, dirty]);
  function patch(i: number, delta: Partial<Room>) {
    edit(rooms.map((r, n) => (n === i ? { ...r, ...delta } : r)));
    touch(true);
    preview(undefined);
    ask(null);
  }
  function reset() {
    source(undefined);
    change({});
    preview(undefined);
    ask(null);
  }
  function read(code: string) {
    reset();
    write(code);
    void run(async () => {
      const value = await request<Order>({ op: "read", order: code });
      write(value.order);
      source(value);
      choose("进货");
      if (value.order === "TEST2201") change(Object.fromEntries(value.lines.map((x) => [x.id, x.qty])));
    });
  }
  const lines = Object.entries(values)
    .filter(([, q]) => q)
    .map(([i, q]) => [+i, q]);
  const common = { order: src?.order, stamp: src?.stamp, rev: src?.rev, kind, lines };
  const [initialVendor,focusVendor]=useState<number>();
  function go(i:number, vendorId?:number) {
    if (busy || dirty) return;
    focusVendor(vendorId);
    view(i);
    ask(null);
    say("");
    warn("");
    if(i===0){select("全部");find("")}
  }
  const tools={busy,run,reload:load,ask,go};
  function save() {
    if (!confirm) return;
    const action = confirm.body as { op: string };
    ask(null);
    void run(async () => {
      const r = await request<{ count?: number }>(action);
      if (["create","manualStart","trial23","caseRetry"].includes(action.op)) {
        reset();
        view(0);
        select("全部");
        find("");
        say(action.op === "create" ? "已创建 " + r.count + " 条测试通知，请看回读结果。" : "任务已提交，请在通知记录中查看结果。");
      } else say("已更新。");
      await load(action.op === "config");
    });
  }
  const filtered = jobs.filter(
    (j) =>
      (filter === "全部" || filter === j.state) &&
      [j.ord, j.data.text, vendor(j.data.vendor), data&&destination(data,j.data.room)].some((x) =>
        x?.toLowerCase().includes(search.toLowerCase().trim()),
      ),
  );
  const demo = src?.order === "TEST2201";
  return (
    <section className="pkb pn">
      <header>
        <div>
          <h2>
            <PackagePlus size={22} />
            通知中心
          </h2>
          <p>
            通知队列　待处理 {queue}　/　待核对 {open}　/　已回读{" "}
            {jobs.filter((j) => j.state === "confirmed").length}
          </p>
        </div>
        <div className="pk-row">
          <span className={"pk-chip " + (online ? "ok" : "")}>
            {online ? "B 在线 " + data?.device.version : "等待 B 上报"}
          </span>
          <button disabled={busy} aria-label="刷新通知记录" onClick={() => void run(() => load())}>
            <RefreshCw size={15} />
          </button>
          <button
            disabled={busy || !data || !!data.center.trial.ref}
            className="pk-danger"
            onClick={() => {
              if (data?.paused)
                ask({ label: "恢复后将继续处理有效的待发任务", body: { op: "pause", value: false } });
              else {
                ask(null);
                void run(async () => {
                  await request({ op: "pause", value: true });
                  await load();
                });
              }
            }}
          >
            {data?.paused ? (
              <>
                <Play size={15} />
                恢复队列
              </>
            ) : (
              <>
                <Pause size={15} />
                暂停队列
              </>
            )}
          </button>
        </div>
      </header>
      <div className={data?.paused ? "pk-warn" : "pk-hint"}>
        {data?.paused
          ? "已暂停新任务。已获提交许可的消息可能仍会发出。"
          : "正式进货只发到已核实的绑定群。手动试发仅限测试群，私聊不打开。"}{" "}
        发送间隔至少 30 秒，30 分钟后未发任务过期。
      </div>
      {data?.center.trial.ref && <div className="pk-warn pk-between">
        联调 {data.center.trial.ref} · {data.center.trial.room}{data.center.trial.manual?" · "+data.center.trial.count+" 次":" → "+data.center.group}，结束后普通队列保持暂停
        <button disabled={busy} onClick={()=>void run(async()=>{await request({op:"pause",value:true});await load()})}>停止联调</button>
      </div>}
      <div className="pk-tabs">
        {tabs.map((x, i) => (
          <button
            aria-pressed={tab === i}
            key={i}
            disabled={busy || (dirty && i !== 6)}
            onClick={() => {
              view(i);
              ask(null);
              say("");
              warn("");
            }}
          >
            {i === 0 ? (
              <ClipboardList size={15} />
            ) : i === 2 ? (
              <Users size={15} />
            ) : (
              <PackagePlus size={15} />
            )}
            {x}{i===9&&!!data?.center.openCount&&<span aria-hidden="true"> ({data.center.openCount})</span>}
          </button>
        ))}
      </div>
      {error && (
        <div className="pk-warn" role="alert">
          {error}
        </div>
      )}
      {(note || busy) && (
        <div role="status" className="pk-hint">
          {busy ? "正在核对…" : note}
        </div>
      )}
      {confirm && (
        <div className="pk-warn pk-between" role="alert" ref={el=>{if(el)el.scrollIntoView({block:"nearest"})}}>
          <b>{confirm.label}</b>
          <div className="pk-row">
            <button onClick={() => ask(null)}>返回</button>
            <button disabled={busy} className="pk-primary" onClick={save}>
              确认操作
            </button>
          </div>
        </div>
      )}
      {data && tab === 0 && (
        <article>
          <div className="pk-between">
            <div className="pk-row">
              <input
                aria-label="查找进货通知"
                placeholder="单号、款号、群名或厂家"
                value={search}
                onChange={(e) => find(e.target.value)}
              />
              <select aria-label="任务状态" value={filter} onChange={(e) => select(e.target.value)}>
                <option>全部</option>
                {Object.entries(states).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </div>
            <button
              className="pk-primary"
              onClick={() => {
                view(1);
                ask(null);
              }}
            >
              创建进货通知
            </button>
          </div>
          {!filtered.length && (
            <div className="pk-empty">暂无匹配任务。可在「新建通知」中读取销售单或尝试三群样例。</div>
          )}
          {filtered.map((j) => (
            <div key={j.id} className="pk-entry">
              <div className="pk-between">
                <b>
                  {destination(data,j.data.room)}　{j.data.kind==="群定位"?"只定位":["下班回复","值班提醒"].includes(j.data.kind)?"下班值班":vendor(j.data.vendor)}
                </b>
                <span className={"pk-chip " + (j.state === "confirmed" ? "ok" : j.state)}>
                  {states[j.state]}
                </span>
              </div>
              <div className="pn-body">{j.data.text}</div>
              <div className="pk-between">
                <small>
                  {j.ord} / 第 {j.rev} 批　{stamp(j.created)} 创建　{stamp(j.updated)} 更新　{j.reason}
                </small>
                {j.state === "queued" && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      ask({ label: "取消待发的 " + j.data.ref + " 单？", body: { op: "cancel", id: j.id } })
                    }
                  >
                    取消待发
                  </button>
                )}
                {j.state === "review" && (
                  <div className="pk-row">
                    {["verified", "unsent"].map((op) => (
                      <button
                        key={op}
                        onClick={() =>
                          ask({
                            label: "已检查群内 " + j.data.ref + " 单，" + states[op] + "？不会自动补发。",
                            body: { op, id: j.id },
                          })
                        }
                      >
                        {states[op]}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          <small>最近 100 条任务。B 已回读表示目标群出现新的右侧气泡，供应商是否接单需另行确认。</small>
        </article>
      )}
      {data && tab === 1 && (
        <article>
          <h3>手动按销售单补充测试</h3>
          <div className="pk-hint">
            此入口独立于进货流水，沿用款号和数量短格式。查看按厂家模板生成的进货请到「进货对照」。请勿对同一业务重复操作。
          </div>
          <div className="pk-row">
            <input
              value={number}
              disabled={busy}
              placeholder="输入完整销售单号"
              aria-label="销售单号"
              onChange={(e) => {
                reset();
                write(e.target.value);
              }}
            />
            <button disabled={!number.trim() || busy} onClick={() => read(number)}>
              读取销售单
            </button>
            <button disabled={busy} onClick={() => read("TEST2201")}>
              载入三群样例
            </button>
          </div>
          {src && (
            <fieldset disabled={busy}>
              <div className="pk-row">
                <b>
                  {src.order}　第 {src.rev} 批
                </b>
                <select
                  aria-label="通知类型"
                  value={kind}
                  onChange={(e) => {
                    choose(e.target.value);
                    preview(undefined);
                    ask(null);
                  }}
                >
                  {["进货", "追加", "更正", "取消"].map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </div>
              <small>
                {demo
                  ? "固定模拟数据，选择后会真实发送到对应测试群。"
                  : "填写本次所需的进货数量，留空的行不会发送。只支持 SJ 款号，勾选群绑定后重新预览。"}
              </small>
              {src.lines.map((x) => (
                <div className="pk-between pk-entry" key={x.id}>
                  <div>
                    <b>
                      {x.code}　{x.title} {x.color}
                    </b>
                    <p>
                      {vendor(x.vendor)} → {dest(x.vendor)}　原单 {Number(x.qty)} {x.unit}
                    </p>
                  </div>
                  <div className="pk-row">
                    {demo ? (
                      <label>
                        <input
                          type="checkbox"
                          checked={!!values[x.id]}
                          onChange={(e) => {
                            preview(undefined);
                            ask(null);
                            change({ ...values, [x.id]: e.target.checked ? x.qty : "" });
                          }}
                        />
                        进货 {x.qty} {x.unit}
                      </label>
                    ) : (
                      <label>
                        本次
                        <input
                          inputMode="decimal"
                          value={values[x.id] || ""}
                          onChange={(e) => {
                            preview(undefined);
                            ask(null);
                            change({ ...values, [x.id]: e.target.value.trim() });
                          }}
                        />
                        {x.unit}
                      </label>
                    )}
                  </div>
                </div>
              ))}
              <div className="pk-row">
                <button
                  disabled={!lines.length || dirty}
                  onClick={() =>
                    void run(async () => {
                      ask(null);
                      preview(await request<Plan>({ ...common, op: "preview" }));
                    })
                  }
                >
                  预览拆单
                </button>
                {dirty && <small>请先处理未保存的群设置。</small>}
              </div>
              {plan && (
                <div className="pk-hint">
                  {plan.parts.map((item) => (
                    <div className="pn-body" key={item.ref}>
                      <b>
                        {data.rooms[item.room - 1].name}　{vendor(item.vendor)}
                      </b>
                      <p>{item.text}</p>
                    </div>
                  ))}
                  <button
                    disabled={data.paused || !!confirm}
                    className="pk-primary"
                    onClick={() =>
                      ask({
                        label:
                          "将向指定测试群实际发送 " + plan.parts.length + " 条通知，确认数量和单位无误？",
                        body: { ...common, op: "create", token: plan.token },
                      })
                    }
                  >
                    <Check size={15} />
                    提交 {plan.parts.length} 条通知
                  </button>
                </div>
              )}
            </fieldset>
          )}
        </article>
      )}
      {data && tab >= 2 && tab <= 5 && (
        <Parallel
          key={tab <= 3 ? "editor" : tab}
          tab={tab}
          initialVendor={initialVendor}
          data={data}
          request={request}
          refresh={() => load(true)}
          states={states}
          toJobs={() => view(0)}
        />
      )}
      {data && tab === 8 && <Manual key={data.base+":"+(data.center.trial.ref||"")} data={data} {...tools} />}
      {data?.discovery && tab === 11 && <Monitor25 data={data} {...tools} />}
      {data?.duty && tab === 10 && <DutyPanel key={data.duty.config.revision} data={data} {...tools} />}
      {data && tab === 9 && <Faults data={data} {...tools} />}
      {data && tab === 7 && <Internal key={data.center.rules.revision+":"+(data.center.trial.ref||"")} data={data}
        run={run} busy={busy} reload={load} ask={ask} />}
      {data && tab === 6 && (
        <article>
          <div className="pk-between">
            <h3>群权限与手动单设置</h3>
            <div className="pk-row">
              <button disabled={busy} onClick={() => void run(() => load(true))}>
                重新载入
              </button>
              <button
                className="pk-primary"
                disabled={busy || !dirty || data.base !== base}
                onClick={() =>
                  ask({
                    label: "改动群配置会取消所有待发通知，保存后请重新核对。",
                    body: { op: "config", rooms, base },
                  })
                }
              >
                保存群设置
              </button>
            </div>
          </div>
          {data.base !== base && <p className="pk-warn">其他管理员已更新，请重新载入。</p>}
          <small>
            一个供应商只能选择一个目标群。关闭通知或改为只读后，仍可能进行群巡检。员工别名用于后续学习配置。
          </small>
          {rooms.map((r, i) => (
            <fieldset key={r.room} disabled={busy} className="pk-entry">
              <div className="pk-between">
                <h3>{r.name}</h3>
                <div className="pk-row">
                  <label>
                    <input
                      type="checkbox"
                      checked={r.enabled}
                      onChange={(e) => patch(i, { enabled: e.target.checked })}
                    />
                    允许进货通知
                  </label>
                </div>
              </div>
              <div className="pn-grid">
                <label>
                  用途
                  <select value={r.role} onChange={(e) => patch(i, { role: e.target.value })}>
                    {["测试群", "采购测试", "只读"].map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  发送优先级
                  <select value={r.priority} onChange={(e) => patch(i, { priority: +e.target.value })}>
                    <option value={1}>优先</option>
                    <option value={2}>普通</option>
                    <option value={3}>低</option>
                  </select>
                </label>
                <label>
                  手动销售单格式
                  <select value={r.format} onChange={(e) => patch(i, { format: e.target.value })}>
                    <option>简短</option>
                    <option>核对</option>
                  </select>
                </label>
              </div>
              <b>关联供应商</b>
              <div className="pk-row">
                {Object.entries(data.vendors).map(([k, v]) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={r.vendors.includes(+k)}
                      disabled={rooms.some((x) => x.room !== r.room && x.vendors.includes(+k))}
                      onChange={(e) =>
                        patch(i, {
                          vendors: e.target.checked ? [...r.vendors, +k] : r.vendors.filter((n) => n !== +k),
                        })
                      }
                    />
                    {v}
                  </label>
                ))}
              </div>
              <label>
                管理员昵称 <small>每行一人</small>
                <textarea
                  rows={2}
                  value={r.staff.join("\n")}
                  onChange={(e) => patch(i, { staff: e.target.value.split("\n") })}
                />
              </label>
            </fieldset>
          ))}
        </article>
      )}
    </section>
  );
}

function Internal({data,busy,run,reload,ask}:{
  data:Data; busy:boolean; run:(task:()=>Promise<void>)=>Promise<void>;reload:()=>Promise<void>;
  ask:(a:{label:string;body:object}|null)=>void;
}) {
  const {rules,group,trial,errors}=data.center;
  const [r,set]=useState(rules);
  const options=Object.entries(data.parallel.routes).filter(([,v])=>["all","sales"].includes(v.mode));
  const [vendor,pick]=useState(options[0]?.[0]||"");
  const [proof,show]=useState<Proof>();
  const dirty=JSON.stringify(r)!==JSON.stringify(rules);
  const locked=busy||!!trial.ref;
  const ready=data.device.version==="0.25.1" && !!data.device.at && data.now-data.device.at<22;
  const rows=["厂家：鑫创艺，送至百鑫","商品：刻度半斤红色3件"];
  if(r.style==="商品优先") rows.reverse();
  const body={vendor:Number(vendor),revision:rules.revision};
  function update(next:Partial<Rules>) {set({...r,...next});show(undefined);ask(null)}
  return <article>
    <div className="pk-between"><h3>{group}</h3><span className="pk-chip">仅内部通知 · 固定群名</span></div>
    <div className="pn-center">
      <div>
        <h4>通知时机</h4>
        {([["sent","进货通知已发送","B 回读成功或人工确认已发后提醒。"],
          ["posted","进货已入库","只提醒新入库并生成进货任务的记录，跳过历史回放。"],
          ["issue","发送异常","找不到厂家、缺绑定、通知失败或待核对时提醒。"]] as const).map(([k,label,desc])=>
          <label key={k}><input type="checkbox" disabled={locked} checked={r[k]} onChange={e=>update({[k]:e.target.checked})}/>
            <span><b>{label}</b><small>{desc}</small></span></label>)}
      </div>
      <div>
        <div className="pk-between"><h4>内部模板示例</h4>
        <select aria-label="内部模板" disabled={locked} value={r.style} onChange={e=>update({style:e.target.value})}>
          <option>厂家优先</option><option>商品优先</option>
        </select></div>
        <div className="pn-body">{[r.sent?"进货通知已发送":r.posted?"进货已入库":"进货通知待核对",...rows,"测试2207原单2206 16:25"].join("\n")}</div>
        <button className="pk-primary" disabled={locked||!dirty} onClick={()=>{ask(null);void run(async()=>{
          await request({op:"center23",...r}); await reload()
        })}}>保存内部规则</button>
      </div>
    </div>
    <h3>两群联调</h3>
    <p>使用固定样例，在普通队列暂停时单独运行 10 分钟。首条回读后才会发送内部提醒。不会重发历史订单。</p>
    <div className="pk-row">
      <select aria-label="联调厂家" value={vendor} disabled={locked} onChange={e=>{pick(e.target.value);show(undefined);ask(null)}}>
        {!options.length&&<option value="">暂无已开启厂家</option>}
        {options.map(([id,v])=><option key={id} value={id}>{data.vendors[+id]} → {v.group}</option>)}
      </select>
      <button disabled={locked||dirty||!vendor||!rules.sent} onClick={()=>{ask(null);void run(async()=>show(await request<Proof>({op:"trialProof23",...body})))}}>预览联调</button>
    </div>
    {(dirty||!rules.sent)&&<p>请先开启「进货通知已发送」并保存规则。</p>}
    {proof&&<><div className="pn-center">
      <div><h4>1　{proof.room}</h4><div className="pn-body">{proof.supplier}</div></div>
      <div><h4>2　{group}</h4><div className="pn-body">{proof.internal}</div></div></div>
      <button className="pk-primary" disabled={locked||!ready||!data.paused} onClick={()=>ask({
        label:"将向"+proof.room+"和"+group+"各试发一条，普通队列保持暂停。",body:{op:"trial23",...body,token:proof.token}})}>启动两群联调</button>
      {!ready&&<p>等待新版 B 在线。</p>}{!data.paused&&<p>请先暂停普通队列。</p>}</>}
    {errors.map(e=><p className="pk-warn" key={e.ref+e.created}>{stamp(e.created)} · 原单 {e.ref} · {e.reason}</p>)}
  </article>
}

type ToolsProps = {
  data:Data; busy:boolean; run:(task:()=>Promise<void>)=>Promise<void>;
  reload:()=>Promise<void>;ask:(a:{label:string;body:object}|null)=>void;
  go:(id:number, vendor?:number)=>void;
};
type ManualProof={token:string;parts:{room:number;text:string;ref:string}[]};
const destination=(d:Data,id:number)=>id===4?d.center.group:id>4?d.discovery?.groups.find(g=>g.room===id)?.name:d.rooms[id-1]?.name;
function Manual({data,busy,run,ask,go}:ToolsProps) {
  const [mode,choose]=useState("search"),[room,which]=useState(2);
  const [count,reps]=useState(1),[gap,delay]=useState(30);
  const [reason,pick]=useState("未找到厂家");
  const routes=Object.entries(data.parallel.routes).filter(([,r])=>["sales","all"].includes(r.mode));
  const [vendor,select]=useState(routes[0]?.[0]||"");
  const [fields,edit]=useState({title:"刻度半斤",color:"红色",qty:"3",unit:"件",warehouse:"百鑫",note:""});
  const [plan,show]=useState<ManualProof>();
  useEffect(()=>{show(undefined)},[data.paused,data.center.rules.revision]);
  const offline=data.device.version!=="0.25.1"||!data.device.at||data.now-data.device.at>=22;
  const locked=busy||!!data.center.trial.ref;
  const target=mode==="search"?room:mode==="custom"?data.rooms.find(x=>x.name===data.parallel.routes[vendor]?.group)?.room||0:4;
  const body={mode,count,gap,reason,vendor:+vendor,room:target,...fields};
  const reset=()=>{show(undefined);ask(null)};
  return <article>
    <div className="pk-between"><h3>手动测试</h3><div className="pk-row">
      <button disabled={busy} onClick={()=>go(4)}>真实进货回放</button>
      <button disabled={busy} onClick={()=>go(7)}>完整两群流程</button></div></div>
    <div className="pn-center">
      <div className="pn-test">
        <label>测试项目<select value={mode} onChange={e=>{reset();choose(e.target.value)}}>
          <option value="search">仅定位群，不发送</option><option value="custom">自定义进货</option>
          <option value="internal">内部通知样例</option><option value="fault">模拟异常</option>
        </select></label>
        {mode==="search"&&<label>定位目标<select value={room} onChange={e=>{reset();which(+e.target.value)}}>
          {[1,2,3,4].map(n=><option key={n} value={n}>{destination(data,n)}</option>)}</select></label>}
        {mode==="fault"&&<label>异常场景<select value={reason} onChange={e=>{reset();pick(e.target.value)}}>
          {data.center.faultTypes.map(v=><option key={v}>{v}</option>)}</select></label>}
        {mode==="custom"&&<>
          <label>厂家<select value={vendor} onChange={e=>{reset();select(e.target.value)}}>
            {!routes.length&&<option>请先绑定进货厂家</option>}
            {routes.map(([id,v])=><option key={id} value={id}>{data.vendors[+id]} · {v.group}</option>)}
          </select></label>
          <div className="pn-pair">
          {([["title","商品"],["color","颜色"],["qty","数量"],["unit","单位"],["warehouse","仓库"],["note","备注"]] as const).map(([k,title])=>
            <label key={k}>{title}<input value={fields[k]} maxLength={k==="note"?8:k==="color"||k==="warehouse"?10:16}
              onChange={e=>{reset();edit({...fields,[k]:e.target.value})}}/></label>)}
          </div></>}
        <div className="pn-pair">
          <label>次数<select value={count} onChange={e=>{reset();reps(+e.target.value)}}>
            {[1,2,3,4,5].map(n=><option key={n}>{n}</option>)}</select></label>
          <label>间隔（秒）<input type="number" min="30" max="180" value={gap||""} onChange={e=>{reset();delay(+e.target.value)}}/></label>
        </div>
        <button className="pk-primary" disabled={locked||!target} onClick={()=>{reset();void run(async()=>show(await request<ManualProof>({...body,op:"manualPreview"})))}}>预览测试</button>
      </div>
      <div>
        <h4>{destination(data,target)||"请先选择厂家"}</h4>
        <p>{mode==="search"?"只核对目标标题。切换会话可能标为已读，不输入聊天内容。":"仅生成带测试编号的通知，不写入 ERP。"} 相同全名选第一个，切换后复核标题。</p>
        {plan?.parts.map(it=><div key={it.ref} className="pn-body">{it.text}</div>)}
        {!plan&&<div className="pn-body">请先预览，核对群名和每条内容。</div>}
        {plan&&<button className="pk-primary" disabled={locked||!data.paused||offline} onClick={()=>ask({
            label:(mode==="search"?"只定位，不发送":"确认实发")+" · "+destination(data,target)+" · "+count+" 次，间隔 "+gap+" 秒",
            body:{...body,op:"manualStart",token:plan.token}})}>{mode==="search"?"执行定位":"执行试发"}</button>}
        <p>{offline?"等待 B 连接。":""}{!data.paused?"开始前请先暂停普通队列，结束后手动恢复。":"联调结束后普通队列仍暂停。"}异常时停止本批，不自动重试。</p>
      </div>
    </div>
  </article>
}

function Faults({data,busy,run,ask,go}:ToolsProps) {
  const [page,setPage]=useState<{offset:number;rows:Fault[]}>(),[only,filter]=useState(true);
  const [proof,show]=useState<{id:string;revision:number;plan:ManualProof}>();
  const offset=page?.offset||0;
  const rows=page?.rows||data.center.cases;
  const load=(n:number)=>{ask(null);show(undefined);if(!n){setPage(undefined);return}
    void run(async()=>setPage({offset:n,...await request<{rows:Fault[]}>({op:"caseList",offset:n})}))};
  const shown=rows.filter(c=>!only||c.state==="待处理");
  return <article>
    <div className="pk-between"><h3>异常处理 · 待处理 {data.center.openCount}</h3>
      <div className="pk-row"><button disabled={busy} onClick={()=>{ask(null);filter(!only);load(0)}}>{only?"查看全部异常":"只看待处理"}</button>
      <button disabled={busy} onClick={()=>go(7)}>提醒设置</button></div></div>
    <p>新进货找不到厂家或绑定群时只提醒通知中心。补绑后先预览，再手动触发。已获发送许可的记录不能重发。</p>
    {!shown.length&&<div className="pk-empty">本页没有匹配的异常。</div>}
    {shown.map(c=>{
      const args={id:c.id,revision:c.revision};
      const ready=c.state==="待处理"&&!busy;
      return <div className="pk-entry" key={c.id}>
        <div className="pk-between"><b>{c.demo?"模拟 · ":""}{c.reason}　{c.ref}</b><span className="pk-chip">{c.state}</span></div>
        <div className="pn-body">{[data.vendors[c.vendor],c.title,c.color,c.qty,c.warehouse].filter(Boolean).join("　")}</div>
        <small>{stamp(c.created)}　{c.delivery?"内部提醒 · "+(states[c.delivery]||c.delivery):"仅记录"}　{states[c.jobState]}</small>
        {c.state==="待处理"&&<div className="pk-row">
          {c.jobState==="review"?<button onClick={()=>go(0)}>核对原通知</button>:<>
            {!c.demo&&c.vendor>0&&<button onClick={()=>go(2,c.vendor)}>补充绑定</button>}
            {c.retry&&!c.demo&&<button disabled={!ready} onClick={()=>{ask(null);void run(async()=>show({...args,plan:await request<ManualProof>({op:"casePreview",...args})}))}}>重新预览</button>}
            {["已处理","已忽略"].map(state=><button key={state} disabled={!ready} onClick={()=>ask({label:"标记为"+state+"？不会再次发送。",body:{op:"caseAction",state,...args}})}>{state==="已处理"?"标记已处理":"忽略本次"}</button>)}
          </>}</div>}
        {ready&&proof?.id===c.id&&proof.revision===c.revision&&<>
          <div className="pn-body">{destination(data,proof.plan.parts[0].room)}{"\n"}{proof.plan.parts[0].text}</div>
          <button disabled={data.paused} onClick={()=>ask({label:"确认重新提交这条进货通知？",body:{op:"caseRetry",...args,token:proof.plan.token}})}>确认重新触发</button>
          {data.paused&&<span> 请先恢复普通队列</span>}</>}
      </div>})}
    <div className="pk-row"><button disabled={busy||!offset} onClick={()=>load(offset-100)}>上一页</button>
    <button disabled={busy||rows.length<100} onClick={()=>load(offset+100)}>下一页</button></div>
  </article>
}

type DutyConfig={revision:number;enabled:boolean;start:string;end:string;style:string;rooms:number[];skip:string[];trial:number;testRoom?:number};
type Shift={wait:number;config:DutyConfig;rooms:number[];templates:Record<string,Record<string,string>>;active:boolean;trial:boolean;phase:string;
  rows:Record<string,{state:string;due:number;alertRef?:string;replyRef?:string}>;desktop:{status?:string;room?:number;at?:number}};
const deskStates:Record<string,string>={
  locked:"桌面已锁定，解锁后自动恢复",background:"企微在后台，等待空闲恢复",missing:"请登录并打开企微",
  minimized:"企微已最小化",restoring:"正在恢复企微",multiple:"请只保留一个企微主窗口",scale:"请使用 100% 缩放",
  busy:"请检查草稿或输入框",title:"等待识别群聊，请保持企微在已确认的群聊",layout:"等待窗口稳定",ready:"企微正在观察",input:"等待空闲",
  draft:"输入框有草稿",stopped:"B 已停止",blocked:"请检查 B 提示",waiting:"正在复核",scroll:"请回到聊天底部",unknown:"等待桌面状态",
};
function dutyDesk(d:Data){
  const s=d.duty.desktop;
  if(!s.at||d.now-s.at>=22)return "B 状态已过期";
  return (deskStates[s.status||""]||"等待复核")+(s.room?" · "+destination(d,s.room):"")
}
function DutyPanel({data,busy,ask,go}:ToolsProps){
  const duty=data.duty, cfg=duty.config;
  const [form,setForm]=useState(cfg),[skip,dates]=useState(cfg.skip.join("，")),[target,select]=useState(cfg.rooms[0]);
  const dirty=JSON.stringify(form)!==JSON.stringify(cfg)||skip!==cfg.skip.join("，");
  const patch=(x:Partial<DutyConfig>)=>{ask(null);setForm({...form,...x})};
  const body={op:"dutySave",revision:cfg.revision,enabled:form.enabled,start:form.start,end:form.end,
    style:form.style,rooms:form.rooms,skip:skip.trim()?skip.trim().split(/[，,\s]+/):[]};
  return <article>
    <div className="pk-between">
      <h3>下班值班 · {data.paused?"队列暂停":duty.trial?"临时测试中":duty.active?"值班中":cfg.enabled?"等待下班":"已关闭"}</h3>
      <button onClick={()=>go(0)}>看发送记录</button>
    </div>
    <div className="pk-hint">{dutyDesk(data)}　·　北京时间，按晚班开始日期计次。每群每晚最多一句。</div>
    <div className="pn-center">
      <div>
        <label><input type="checkbox" checked={form.enabled} onChange={e=>patch({enabled:e.target.checked})}/>开启每日下班值班</label>
        <div className="pn-test">
          <div className="pn-pair">
            <label>晚班开始<input type="time" value={form.start} onChange={e=>patch({start:e.target.value})}/></label>
            <label>次日结束<input type="time" value={form.end} onChange={e=>patch({end:e.target.value})}/></label>
          </div>
          <label>暂停值班的日期（可留空）<input placeholder="例如 2027-01-01，2027-01-02" value={skip} onChange={e=>{ask(null);dates(e.target.value)}}/></label>
          <label>回复模板<select value={form.style} onChange={e=>patch({style:e.target.value})}><option value="standard">标准版</option><option value="short">简短版</option></select></label>
        </div>
        <div className="pk-row">{data.rooms.map(r=><label key={r.room}><input type="checkbox" checked={form.rooms.includes(r.room)}
          onChange={e=>patch({rooms:e.target.checked?[...form.rooms,r.room]:form.rooms.filter(n=>n!==r.room)})}/>{r.name}</label>)}</div>
        <button className="pk-primary" disabled={busy||!dirty||!form.rooms.length} onClick={()=>ask({label:"保存值班设置并取消尚未发出的旧值班任务？进货设置保持不变。",body})}>保存值班设置</button>
      </div>
      <div>
        <h4>自动回复预览</h4>
        {Object.entries({night:"晚上",dawn:"凌晨",morning:"早上 06:00 起"}).map(([k,text])=>
          <div key={k} className="pk-entry"><b>{text}</b><p>{duty.templates[form.style][k]}</p></div>)}
        <p>上方勾选项仅控制原三个测试群。已绑定进货群不值班，其他新群自动按客户群值班，通知中心只接收提醒。仅新客户文字触发。确认新消息后等待 {duty.wait} 秒，先通知北极星通知中心，确认送达后再复核原群。人工接手、身份不明或超时就停止。无自动对话或群指令。</p>
      </div>
    </div>
    {data.rooms.map(r=>{
      const x=duty.rows[r.room];
      return <div className="pk-entry pk-between" key={r.room}><b>{r.name}</b><span>{x?.state||"暂无新任务"}
        {x?.state==="等待人工"?" · "+Math.max(0,x.due-data.now)+" 秒":""}
        {x?.alertRef?"　内部 "+x.alertRef:""}{x?.replyRef?"　原群 "+x.replyRef:""}</span></div>})}
    <h4>临时模拟下班</h4>
    <p>正常值班时段外可选一个测试群运行 30 分钟。仅处理开始后新到的消息，会在内部群和选中的群实际发送。</p>
    <div className="pk-row">
      <select aria-label="临时值班群" disabled={duty.trial} value={duty.trial?cfg.testRoom:target} onChange={e=>{ask(null);select(+e.target.value)}}>
        {cfg.rooms.map(g=><option key={g} value={g}>{destination(data,g)}</option>)}
      </select>
      <button disabled={busy||dirty||(!duty.trial&&(data.paused||duty.active||!!data.center.trial.ref))}
        onClick={()=>ask({label:duty.trial?"停止临时值班并取消本轮未发任务？":"仅在"+destination(data,target)+"和通知中心实测 30 分钟？",
          body:{op:"dutyTrial",revision:cfg.revision,room:target,value:!duty.trial}})}>
        {duty.trial?"停止临时值班":"模拟下班 30 分钟"}</button>
      {duty.trial&&<span>截至 {stamp(cfg.trial)}</span>}
    </div>
  </article>
}

type Seen25={room:number;name:string;mode:string;revision:number;staff:string[];first:number;duty:boolean;
  proof?:string;badge?:number;checked?:number;latest?:number;status?:string;unread?:boolean;bursts?:number};
type Directory25={groups:Seen25[];scan:{at?:number;other?:number;skipped?:number;total?:number;page?:number;full?:boolean}};
const when25=(t?:number)=>t?stamp(t):"—";
function Monitor25({data,ask,busy,go}:ToolsProps){
  const {groups,scan}=data.discovery;
  const [text,query]=useState(""),[filter,pick]=useState("全部"),[active,choose]=useState(0);
  const live=!!scan.at&&data.now-scan.at<40;
  const shown=groups.filter(g=>g.name.toLowerCase().includes(text.toLowerCase().trim())&&
    (filter==="全部"||(filter==="未读"?g.unread:filter==="已开值班"?g.duty||g.room<=3&&data.duty.config.rooms.includes(g.room):g.mode===filter)));
  return <article className="pn25">
    <div className="pk-between"><h3>群聊监控</h3><button onClick={()=>go(10)}>值班时间与话术</button></div>
    <div className="p25-stats">{[
      ["确认群聊",groups.length],["仍有未读标记",groups.filter(g=>g.unread).length],
      ["自动识别客户群",groups.filter(g=>g.mode==="客户群").length],["最近扫描",when25(scan.at)]
    ].map(([label,n])=><div key={label}><small>{label}</small><strong>{n}</strong></div>)}</div>
    <p className={live&&!scan.full?"pk-hint":"pk-warn"}>
      {data.paused?"队列暂停":live?"扫描中":"等待 B 更新"}　{dutyDesk(data)}　{scan.total?"企微有总未读标记":"未检测到总红点"}
      {!!scan.other&&"　当前页另有 "+scan.other+" 个未归属红点"}{scan.full&&"　已达到群容量上限"}
    </p>
    <p>除进货群、三个测试群和通知中心外，确认的群聊自动按客户群值班，无需填写群名。打开群聊会标为已读。私聊不打开。</p>
    <div className="pk-row">
      <input value={text} onChange={e=>{query(e.target.value);ask(null)}} placeholder="按群名搜索" aria-label="按群名搜索"/>
      <select aria-label="群聊筛选" value={filter} onChange={e=>{pick(e.target.value);ask(null)}}>
        {["全部","未读","已开值班","客户群","进货群","原有规则"].map(x=><option key={x}>{x}</option>)}
      </select>
    </div>
    {!shown.length&&<p>暂无匹配群。请确认 B 已入群，企微可看到完整群名。</p>}
    {shown.map(g=><section className="p25-room" key={g.room}>
      <div className="pk-between"><div><b>{g.name}</b>　{g.unread&&<span className="pk-chip">未读</span>} {g.mode==="客户群"?"自动识别 · 客户群":g.mode}　
        {g.room===4?"仅通知":(g.duty||g.room<=3&&data.duty.config.rooms.includes(g.room))?(data.duty.config.enabled?(data.paused?"队列暂停":data.duty.active&&data.duty.rooms.includes(g.room)?"值班中":"按时段值班"):"值班总开关关闭"):"不回复"}</div>
        {g.mode==="客户群"&&<button disabled={busy} onClick={()=>{ask(null);choose(active===g.room?0:g.room)}}>{active===g.room?"收起":"员工昵称"}</button>}</div>
      <p>上次查看　{when25(g.checked)}　　上次未读　{when25(g.badge)}　　{g.status||"等待检查"}
        {data.duty.rows[g.room]&&"　·　"+data.duty.rows[g.room].state}</p>
      {g.mode==="客户群"&&active===g.room&&<GroupForm25 key={g.revision} row={g} ask={ask} busy={busy}/>}
    </section>)}
  </article>
}
function GroupForm25({row,ask,busy}:{row:Seen25;ask:ToolsProps["ask"];busy:boolean}){
  const [staff,setNames]=useState(row.staff.join("\n"))
  const names=staff.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
  const body={op:"group25",room:row.room,name:row.name,revision:row.revision,staff:names}
  const dirty=JSON.stringify(names)!==JSON.stringify(row.staff)
  return <div className="p25-form">
    <div>首次确认　{when25(row.first)}　·　{row.proof}　·　无需手动开启值班</div>
    <label>本群员工昵称（每行一个）<textarea value={staff} rows={3} onChange={e=>{ask(null);setNames(e.target.value)}}/></label>
    <p>员工昵称可留空。B 本机发言或名单内员工发言视为人工接手。保存后会重新核对本群待处理消息。</p>
    <button className="pk-primary" disabled={!dirty||busy} onClick={()=>ask({label:"保存「"+row.name+"」的员工昵称？不改变值班范围。",body})}>保存员工昵称</button>
  </div>
}
