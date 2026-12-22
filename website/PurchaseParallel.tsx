import { useEffect, useState } from "react";
import { ArrowRight, Check, ChevronRight, Eye, History, RefreshCw } from "lucide-react";

export type Recipe = { template: string; arrival: string; note: string };
type Rule = Recipe & {
  group: string;
  future: string;
  formal?: boolean;
  pending?: string;
  inherit: boolean;
  mode: string;
  since?: number;
  name?: string;
};
export type Pilot = {
  routes: Record<string, Rule>;
  default: Recipe;
  fields: string[];
  marks: string[];
  history: { revision: number; target: number; created: number; body: Recipe }[];
  pulse: { ok?: boolean; at?: number };
};
type Scope = {
  parallel: Pilot;
  rooms: { name: string; enabled: boolean; role: string; vendors: number[] }[];
  base: number;
  vendors: Record<number, string>;
  paused: boolean;
  now: number;
};
type Item = {
  title: string;
  color: string;
  warehouse: string;
  qty: string;
  unit: string;
  pack: number;
  id: number;
  code: string;
  vendor: number;
  ts: number;
  doc: string;
  origin: string;
  issue: string;
  used?: boolean;
};
type Review = Item & {
  mode: string;
  state: string;
  mark: string;
  elapsed: number | null;
  text: string;
  group: string;
  created: number;
  reason: string;
};
type Plan = { parts: { text: string; room: number }[]; token: string };
type Props = {
  initialVendor?:number;
  data: Scope;
  tab: number;
  request: <T>(b?: object) => Promise<T>;
  refresh: () => Promise<void>;
  states: Record<string, string>;
  toJobs: () => void;
};
const stamp = (s: number) =>
  new Date(s * 1000).toLocaleString("zh-CN", { hour12: false, timeZone: "Asia/Shanghai" });
const standard = "商品：{商品}\n颜色：{颜色}\n进货：{进货量}\n备注：送至{仓库}";
const modes: Record<string, string> = {
  off: "关闭自动跟踪",
  observe: "只记录，不发送",
  sales: "仅开单补货",
  all: "开单补货及单独进货",
};
const today = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
function Details({ x }: { x: Item }) {
  return (
    <div className="pn-details">
      <b>
        {x.code}　{x.title}　{x.color}　{x.qty}
        {x.unit}
        {x.pack > 0 ? "（" + Number(x.qty) / x.pack + "件）" : ""}
      </b>
      <small>
        {x.origin} · {x.warehouse} · {stamp(x.ts)} · {x.doc}
      </small>
    </div>
  );
}
function initial(data: Scope, id: number): Rule {
  const old = id in data.parallel.routes ? data.parallel.routes[id] : undefined,
    bound = data.rooms.find((r) => r.vendors.includes(id));
  return {
    ...data.parallel.default,
    inherit: id !== 0,
    future: "",
    mode: "off",
    ...(old ?? {}),
    group: bound?.name || old?.group || "",
  };
}
export default function Parallel({ data, initialVendor, tab, request, refresh, states, toJobs }: Props) {
  const cfg = data.parallel;
  const names = Object.entries(data.vendors).sort(
    ([a], [b]) => Number(!!cfg.routes[b]) - Number(!!cfg.routes[a]),
  );
  const [id, setId] = useState(initialVendor && data.vendors[initialVendor] ? initialVendor : +(names[0]?.[0] || 0));
  const [supplier, setSupplier] = useState("");
  const [form, setForm] = useState(() => initial(data, id)),
    [revision, rev] = useState(data.base);
  const [busy, wait] = useState(false),
    [error, warn] = useState(""),
    [message, say] = useState("");
  const [draft, proof] = useState(""),
    [dirty, touch] = useState(false),
    [asking, ask] = useState(false);
  const [samples, list] = useState<Item[]>([]),
    [keys, select] = useState<number[]>([]),
    [plan, show] = useState<Plan>();
  const [date, day] = useState(today()),
    [report, fill] = useState<Review[]>([]),
    [scope, range] = useState("全部"),
    [filter, find] = useState("");
  const current = cfg.routes[id],
    body = { ...form, vendor: id, base: revision };
  const group = data.rooms.find((r) => r.name === form.group),
    known = !!group?.enabled && group.role !== "只读";
  const recipe = form.inherit ? cfg.default : form;
  const editing = tab === 2 || tab === 3;
  const pulse = cfg.pulse;
  const healthy = pulse.ok && pulse.at && data.now - pulse.at < 65;
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    wait(true);
    say("");
    warn("");
    try {
      await fn();
    } catch (e) {
      warn(e instanceof Error ? e.message : "加载失败，请刷新。");
    } finally {
      wait(false);
    }
  }
  function change(p: Partial<Rule>) {
    setForm({ ...form, ...p });
    touch(true);
    ask(false);
    proof("");
    warn("");
    say("");
  }
  function pick(k: number) {
    if (dirty && !window.confirm("放弃未保存的模板及群配置？")) return;
    setSupplier("");
    setId(k);
    setForm(initial(data, k));
    rev(data.base);
    touch(false);
    proof("");
    say("");
    warn("");
    ask(false);
    show(undefined);
    select([]);
    list([]);
  }
  useEffect(() => {
    if (!dirty) {
      setForm(initial(data, id));
      rev(data.base);
    }
  }, [data.base, id, dirty]);
  function bindSupplier(remove=false) {
    const group=remove ? "" : supplier.trim();
    if (!id || (!remove && !group) || busy || revision!==data.base) return;
    if (remove && !window.confirm("解除「"+current?.group+"」的正式绑定？后续新进货将停止发送，该群恢复客户群规则。")) return;
    void run(async () => {
      const result=await request<{pending:boolean}>({op:"bind30",base:revision,vendor:id,group});
      setSupplier("");
      show(undefined);
      select([]);
      ask(false);
      await refresh();
      say(remove ? "已解除绑定。" : result.pending ? "已保存，等待 B 搜索并确认群聊。确认前的进货请人工处理。" : "已启用正式通知。");
    });
  }
  function reload() {
    if (tab === 4 && id)
      void run(async () => {
        select([]);
        show(undefined);
        list([]);
        list((await request<{ rows: Item[] }>({ op: "samples", vendor: id })).rows);
      });
    if (tab === 5)
      void run(async () => {
        fill([]);
        fill((await request<{ rows: Review[] }>({ op: "report", date })).rows);
      });
  }
  useEffect(reload, [id, date, tab]);
  useEffect(() => {
    if (tab !== 5 || busy || date !== today()) return;
    let valid = true;
    const t = setInterval(() => {
      void request<{ rows: Review[] }>({ op: "report", date })
        .then((r) => {
          if (valid) fill(r.rows);
        })
        .catch(() => {
          if (valid) warn("日报更新失败，请重试");
        });
    }, 15000);
    return () => {
      valid = false;
      clearInterval(t);
    };
  }, [date, tab, busy]);
  const chosen = report.filter(
    (x) =>
      (scope === "全部" || x.mode === scope) &&
      (!filter ||
        [
          x.doc,
          x.code,
          x.title,
          x.color,
          x.origin,
          data.vendors[x.vendor],
          x.group,
          x.mark,
          states[x.state],
          x.reason,
        ]
          .join(" ")
          .includes(filter)),
  );
  const checked = chosen.filter((x) => x.mark !== "未核对"),
    right = checked.filter((x) => x.mark === "正确").length;
  const times = chosen.flatMap((x) => (x.elapsed === null ? [] : [x.elapsed]));
  const read = chosen.filter((x) => x.state === "confirmed").length;
  const errors = chosen.filter(
    (x) => ["skipped", "unsent", "review", "expired", "cancelled"].includes(x.state) && x.mode !== "观察",
  ).length;
  const cards = [
    ["进货明细", chosen.length],
    ["B 已回读", read],
    [
      "等待 / 异常",
      chosen.filter((x) => ["queued", "reserved", "submitted"].includes(x.state)).length + " / " + errors,
    ],
    ["平均回读", times.length ? Math.round(times.reduce((a, b) => a + b, 0) / times.length) + " 秒" : "—"],
    ["人工已核", checked.length + " / " + chosen.length],
    ["核对正确率", checked.length ? ((right / checked.length) * 100).toFixed(1) + "%" : "待核对"],
  ];
  return (
    <article>
      <div className="pk-between">
        <h3>
          {tab === 2
            ? "供应商与企微群"
            : tab === 3
              ? "通知模板"
              : tab === 4
                ? "真实进货对照"
                : "进货测试日报"}
        </h3>
        {Object.values(cfg.routes).some((x) => x.mode !== "off") && (
          <span className={"pk-chip " + (healthy ? "ok" : "review")}>
            {healthy ? "跟踪正常 · " + stamp(pulse.at!) : "等待进货扫描"}
          </span>
        )}
      </div>
      {error && (
        <div role="alert" className="pk-warn">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="pk-hint">
          {message}
        </div>
      )}
      {editing && (
        <div className="pn-layout">
          <div className="pn-suppliers">
            {[[0, "通用模板"] as const, ...names].map(([k, v]) => (
              <button key={k} aria-pressed={+k === id} onClick={() => pick(+k)} disabled={busy}>
                <span>
                  <b>{v}</b>
                  <small>
                    {+k === 0
                      ? "所有继承通用模板的厂家"
                      : cfg.routes[k]
                        ? cfg.routes[k].group + " · " + (cfg.routes[k].formal ? (cfg.routes[k].pending ? "待核实" : "正式通知") : modes[cfg.routes[k].mode])
                        : "未配置跟踪"}
                  </small>
                </span>
                <ChevronRight size={15} />
              </button>
            ))}
          </div>
          <div className="pn-editor">
            <div className="pk-between">
              <h3>
                {id ? data.vendors[id] : "通用模板"}
                {dirty ? " · 未保存" : ""}
              </h3>
              <button disabled={busy} onClick={() => pick(id)}>
                重新载入
              </button>
            </div>
            {!!id && tab===2 && (
              <section className="pk-hint">
                <div className="pk-between">
                  <b>正式进货群 · {data.vendors[id]}</b>
                  {current?.formal && <span>{current.group} · {current.pending ? "等待 B 核实" : "已启用"}</span>}
                </div>
                <p>保存即替换该厂家旧绑定。B 搜索并确认群聊后，自动发送新开单补货和单独进货，不带测试字样。该群不参与下班回复。</p>
                <div className="pk-row">
                  <input aria-label="正式进货群全名" placeholder="输入企微群全名" maxLength={24} value={supplier}
                    onChange={e=>setSupplier(e.target.value)} disabled={busy || dirty}/>
                  <button className="pk-primary" disabled={busy || dirty || !supplier.trim() || revision!==data.base}
                    onClick={()=>bindSupplier()}>保存并自动启用</button>
                  {current?.formal && <button disabled={busy || dirty || revision!==data.base} onClick={()=>bindSupplier(true)}>解除绑定</button>}
                </div>
                {current?.pending && <p>核实前的进货需人工处理。请确认 B 已入群、群名正确且队列已开启。</p>}
                {dirty && <p>请先保存模板或重新载入，再绑定正式群。</p>}
                {current?.future && <p>旧备忘（不会启用）　{current.future}</p>}
              </section>
            )}
            {current?.formal ? <p className="pn-body">正式通知使用标准四行模板，备注末尾附单号。请在群管理中改绑或解除绑定。</p> :
            <fieldset disabled={busy}>
              {!!id && (
                <>
                  {tab === 3 && form.group ? (
                    <p className="pk-hint">
                      {form.group} · {modes[form.mode]}　可在「群管理」更改
                    </p>
                  ) : (
                    <>
                      <div className="pn-pair">
                        <label>
                          试发群全名
                          <input
                            value={form.group}
                            list="pn-test-rooms"
                            placeholder="填写或选择测试群全名"
                            onChange={(e) => change({ group: e.target.value.trim() })}
                          />
                        </label>
                        <datalist id="pn-test-rooms">
                          {data.rooms.map((r) => (
                            <option value={r.name} key={r.name} />
                          ))}
                        </datalist>
                        <label>
                          新进货处理方式
                          <select value={form.mode} onChange={(e) => change({ mode: e.target.value })}>
                            {Object.entries(modes).map(([k, v]) => (
                              <option key={k} value={k}>
                                {v}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      <div className="pk-row">
                        {data.rooms.map((r) => (
                          <button
                            key={r.name}
                            className={form.group === r.name ? "pk-primary" : ""}
                            onClick={() => change({ group: r.name })}
                          >
                            {r.name}
                          </button>
                        ))}
                      </div>
                      {!known && <small>下方配置仅用于测试群。正式通知请使用上方正式进货群入口。</small>}
                      {current?.since && <small>上次启用或切换范围　{stamp(current.since)}</small>}
                    </>
                  )}
                  <label className="pn-check">
                    <input
                      type="checkbox"
                      checked={form.inherit}
                      onChange={(e) => change({ inherit: e.target.checked })}
                    />
                    沿用通用模板
                  </label>
                </>
              )}
              <label>
                通知正文
                <textarea
                  rows={4}
                  value={recipe.template}
                  disabled={form.inherit}
                  placeholder={standard}
                  onChange={(e) => change({ template: e.target.value })}
                />
              </label>
              {!form.inherit && (
                <div className="pk-row pn-tokens">
                  {cfg.fields.filter((x) => form.template.includes("\n") ? ["进货备注","到货时间"].includes(x) : x !== "进货量").map((x) => (
                    <button key={x} onClick={() => change({ template: form.template + "{" + x + "}" })}>
                      {"{" + x + "}"}
                    </button>
                  ))}
                  <button onClick={() => change({ template: standard })}>恢复标准格式</button>
                </div>
              )}
              <small>
                标准格式分四行。整件进货按件显示，零散进货保留原数量和单位。备注自动填入仓库，试发时附测试编号和“请勿备货”。
              </small>
              {!form.inherit && (
                <div className="pn-pair">
                  <label>
                    进货备注
                    <input
                      value={form.note}
                      maxLength={10}
                      onChange={(e) => change({ note: e.target.value })}
                      placeholder="仅用于备注变量"
                    />
                  </label>
                  <label>
                    到货时间
                    <input
                      value={form.arrival}
                      maxLength={10}
                      onChange={(e) => change({ arrival: e.target.value })}
                      placeholder="例如明天下午"
                    />
                  </label>
                </div>
              )}
              <small>备注和时间只取此处设置的固定短语。不要填写客户资料。预览使用模拟商品，不发送。</small>
              {draft && (
                <div className="pn-body">
                  <small>试发示例 · 一条消息</small>
                  <br />
                  {draft}
                </div>
              )}
              {revision !== data.base && <div className="pk-warn">设置已变化，请重新载入。</div>}
              <div className="pk-row">
                <button
                  disabled={!!id && !form.group}
                  onClick={() =>
                    void run(async () => {
                      proof((await request<{ text: string }>({ ...body, op: "proof" })).text);
                    })
                  }
                >
                  <Eye size={15} />
                  预览模板
                </button>
                <button
                  className="pk-primary"
                  disabled={
                    !dirty || revision !== data.base || (!!id && (!group || (!known && form.mode !== "off")))
                  }
                  onClick={() =>
                    void run(async () => {
                      proof((await request<{ text: string }>({ ...body, op: "proof" })).text);
                      ask(true);
                    })
                  }
                >
                  保存配置
                </button>
              </div>
              {asking && (
                <div className="pk-warn">
                  <p>
                    {id
                      ? data.vendors[id] +
                        " → " +
                        form.group +
                        " · " +
                        modes[form.mode] +
                        "。绑定会同步到群管理，启用或改变范围只跟踪之后的新进货。"
                      : "更改所有继承通用模板的厂家。"}
                  </p>
                  <div className="pk-row">
                    <button onClick={() => ask(false)}>返回修改</button>
                    <button
                      className="pk-primary"
                      onClick={() =>
                        void run(async () => {
                          await request({ ...body, op: "route" });
                          ask(false);
                          touch(false);
                          await refresh();
                          say("已保存。没有补发历史记录。");
                        })
                      }
                    >
                      <Check size={15} />
                      确认保存
                    </button>
                  </div>
                </div>
              )}
            </fieldset>}
            <details>
              <summary>
                <History size={14} /> 模板版本
              </summary>
              {!cfg.history.some((x) => x.target === id) && <p>暂无历史版本</p>}
              {cfg.history
                .filter((x) => x.target === id)
                .map((h) => (
                  <div className="pk-entry" key={h.revision}>
                    <small>
                      第 {h.revision} 版 · {stamp(h.created)}
                    </small>
                    <p className="pn-recipe">{h.body.template}</p>
                    <button
                      onClick={() =>
                        change({
                          template: h.body.template,
                          note: h.body.note,
                          arrival: h.body.arrival,
                          inherit: false,
                        })
                      }
                    >
                      恢复到编辑框
                    </button>
                  </div>
                ))}
            </details>
          </div>
        </div>
      )}
      {tab === 4 && (
        <>
          <div className="pk-row">
            <select aria-label="进货厂家" value={id} disabled={busy} onChange={(e) => pick(+e.target.value)}>
              {names.map(([k, v]) => (
                <option value={k} key={k}>
                  {v}
                </option>
              ))}
            </select>
            <ArrowRight size={16} />
            <b>{current?.formal ? "正式群禁止历史回放" : current?.group || "请先配置试发群"}</b>
            <button disabled={busy} onClick={reload}>
              <RefreshCw size={15} />
              刷新明细
            </button>
          </div>
          <small>
            最近 30 天内的已确认进货，每家最多显示 60
            行。仅选未登记的历史记录。每条明细独立编号，回放会向测试群实际发送。自动跟踪和回放共用去重记录。
          </small>
          {!samples.length && !busy && <div className="pk-empty">没有匹配的入库明细</div>}
          {samples.map((x) => (
            <div className="pk-entry" key={x.id}>
              <label className="pn-check">
                <input
                  type="checkbox"
                  disabled={busy || !current || current.formal || x.used || !!x.issue}
                  checked={keys.includes(x.id)}
                  onChange={(e) => {
                    select(e.target.checked ? [...keys, x.id] : keys.filter((k) => k !== x.id));
                    show(undefined);
                    ask(false);
                  }}
                />
                <Details x={x} />
                {(x.used || x.issue) && <span className="pk-chip">{x.used ? "已登记" : x.issue}</span>}
              </label>
            </div>
          ))}
          <div className="pn-actions">
            {plan &&
              plan.parts.map((x) => (
                <div className="pn-body" key={x.text}>
                  <small>{data.rooms[x.room - 1].name}</small><br />{x.text}
                </div>
              ))}
            <div className="pk-row">
              <button
                disabled={busy || !keys.length || keys.length > 10}
                onClick={() =>
                  void run(async () => {
                    ask(false);
                    show(await request<Plan>({ op: "simulate", ids: keys }));
                  })
                }
              >
                预览所选 {keys.length} 条
              </button>
              {plan && (
                <button className="pk-primary" disabled={busy || data.paused} onClick={() => ask(true)}>
                  回放至测试群
                </button>
              )}
              {asking && plan && (
                <>
                  <b>确认实发 {plan.parts.length} 条？</b>
                  <button onClick={() => ask(false)}>返回</button>
                  <button
                    disabled={busy || data.paused}
                    onClick={() =>
                      void run(async () => {
                        await request({ op: "replay", ids: keys, token: plan.token });
                        await refresh();
                        toJobs();
                      })
                    }
                  >
                    确认实发
                  </button>
                </>
              )}
            </div>
          </div>
        </>
      )}
      {tab === 5 && (
        <>
          <div className="pk-row">
            <input
              type="date"
              aria-label="日报日期"
              value={date}
              disabled={busy}
              onChange={(e) => {
                if (e.target.value) day(e.target.value);
              }}
            />
            <select aria-label="任务来源" value={scope} onChange={(e) => range(e.target.value)}>
              {["全部", "自动", "回放", "观察"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
            <input
              type="search"
              aria-label="筛选日报"
              placeholder="厂家、款号、入库单、群或标注"
              value={filter}
              onChange={(e) => find(e.target.value)}
            />
            <button disabled={busy} onClick={reload}>
              <RefreshCw size={15} />
              刷新日报
            </button>
          </div>
          <div className="pn-metrics">
            {cards.map(([k, v]) => (
              <div key={k}>
                <small>{k}</small>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          <small>
            按北京时间登记日和当前筛选统计。自动任务从进货确认起计时，回放从创建任务起计时。正确率仅统计人工已核对的明细。B
            回读只表示本机出现匹配气泡。
          </small>
          {!!checked.length && (
            <p>
              {cfg.marks
                .filter((m) => m !== "未核对")
                .map((m) => m + " " + checked.filter((x) => x.mark === m).length)
                .join("　")}
            </p>
          )}
          {!chosen.length && <div className="pk-empty">{busy ? "读取中…" : "暂无符合条件的进货明细"}</div>}
          {chosen.map((x) => (
            <div key={x.id} className="pk-entry">
              <div className="pk-between">
                <b>
                  {data.vendors[x.vendor]}　{x.group || "未发出"}　·　{x.mode}
                </b>
                <span className={"pk-chip " + (x.state === "confirmed" ? "ok" : "review")}>
                  {states[x.state] || "未发送"}
                  {x.elapsed !== null ? " · " + x.elapsed + " 秒" : ""}
                </span>
              </div>
              <Details x={x} />
              {x.text && <div className="pn-body">{x.text}</div>}
              <div className="pk-between">
                <small>
                  {stamp(x.created)} 登记　{x.issue || x.reason}
                </small>
                <div className="pk-row">
                  人工核对
                  <select
                    aria-label={"核对" + x.doc}
                    value={x.mark}
                    disabled={busy}
                    onChange={(e) => {
                      const mark = e.target.value;
                      void run(async () => {
                        fill(
                          (
                            await request<{ rows: Review[] }>({
                              op: "mark",
                              item: x.id,
                              mark,
                              was: x.mark,
                              date,
                            })
                          ).rows,
                        );
                        say("已更新核对结果");
                      });
                    }}
                  >
                    {cfg.marks.map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
          ))}
        </>
      )}
    </article>
  );
}
