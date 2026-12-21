import { useEffect, useState, useRef } from "react";
import {
  BookOpen,
  CheckCircle2,
  ChevronRight,
  FileUp,
  History,
  MessageCircleQuestion,
  Plus,
  RefreshCw,
  Search,
  Send,
  Sparkles,
} from "lucide-react";

type Card = {
  id: string;
  title: string;
  answer: string;
  source: string;
  aliases: string[];
  exclude: string[];
  topic: string;
  groups: number[];
  sku: string;
  starts: string;
  expires: string;
  audience: string;
  revision: number;
  reviewer: string;
};
type Doc = { live: Card | null; draft: Card | null; changed: number };
type Info = {
  revision: number;
  documents: Doc[];
  topics: Record<string, string>;
  editable: string[];
  device: { version?: string; seen?: number; worker?: string };
  now: number;
  digest: string;
  changes: { event: string; key: string; actor: number; op: string; card: Card; at: number }[];
  events: {
    at: number;
    case: string;
    g: number;
    topics: string[];
    route: string;
    sku: string;
    topicId: string;
    revision: number;
    variant: string;
  }[];
};
type Result = {
  route: string;
  match: Card | null;
  facts: { topics: string[]; sku: string; grams: number; qty: string };
};
const routes: Record<string, string> = {
  manual: "转人工处理",
  faq: "标准话术",
  gap: "需要补充知识",
  erp: "查询实时库存",
  model: "由原有模型判断",
  expired: "有效期外",
  excluded: "排除条件",
  conflict: "存在冲突",
};
const actions: Record<string, string> = {
  save: "保存草稿",
  publish: "审核发布",
  withdraw: "撤回",
  discard: "丢弃草稿",
  restore: "恢复草稿",
};
const date = (n = 0) => new Date(Date.now() + 8 * 3600000 + 86400000 * n).toISOString().slice(0, 10);
const stamp = (v: number) => new Date(v * 1000).toLocaleString("zh-CN", { hour12: false });
const blank = (): Card => ({
  id: "",
  title: "",
  topic: "box",
  aliases: [],
  exclude: [],
  groups: [1, 2, 3],
  sku: "",
  answer: "",
  audience: "external",
  source: "",
  starts: date(),
  expires: date(90),
  revision: 1,
  reviewer: "",
});
const cardOf = (d: Doc) => (d.draft || d.live)!;
const stateOf = (d: Doc) =>
  d.draft
    ? d.draft.audience === "internal"
      ? "内部"
      : "草稿"
    : d.live!.expires < date()
      ? "已过期"
      : d.live!.starts > date()
        ? "待生效"
        : d.live!.reviewer.startsWith("测试样例")
          ? "测试样例"
          : "已发布";
const split = (s: string) => s.split(/[|｜\n]/);
async function api<T>(body?: object): Promise<T> {
  const json = body ? JSON.stringify(body) : undefined;
  if (json && new TextEncoder().encode(json).length > 8050) throw Error("内容过长，请拆分成多张卡片。");
  const response = await fetch("/api/polaris/knowledge", {
    method: body ? "POST" : "GET",
    body: json,
    credentials: "same-origin",
    cache: "no-store",
    headers: { "X-Polaris-Admin": "1", "Content-Type": "application/json" },
    signal: AbortSignal.timeout(12500),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw Error(
      typeof data?.error === "string"
        ? data.error
        : response.status === 403
          ? "请使用管理员账号重新登录。"
          : "知识库暂时无法访问，请重试。",
    );
  return data;
}
function parseDocument(name: string, text: string) {
  const raw = text
    .replace(/^\uFEFF/, "")
    .replace(/\r/g, "")
    .trim();
  const cards: Card[] = [];
  const add = (q: string, a: string) => {
    q = q.trim();
    a = a.trim().replace(/\s*\n\s*/g, " ");
    if (!q || !a || a.length > 480 || q.length > 70)
      throw Error("每段需要问法和答复，标题最多 70 字，答复最多 480 字。");
    cards.push({
      ...blank(),
      title: q,
      aliases: [q],
      answer: a,
      source: name.slice(0, 110),
      audience: "internal",
    });
  };
  if (/\.csv$/i.test(name)) {
    for (const [i, line] of raw.split("\n").entries()) {
      if (!line.trim()) continue;
      const cells = line.match(/^\s*("(?:[^"]|"")*"|[^,]*)\s*,\s*("(?:[^"]|"")*"|[^,]*)\s*$/);
      if (!cells) throw Error("CSV 需要两列，分别放问题和答复。");
      const [q, a] = cells.slice(1).map((x) => x.replace(/^"|"$/g, "").replace(/""/g, '"'));
      if (i === 0 && /^(问题|问法|question)$/i.test(q)) continue;
      add(q, a);
    }
  } else {
    for (const part of raw.split(/\n\s*\n|\n(?=(?:#{1,5}\s|[问Q][:：]))/i)) {
      const [q, ...answer] = part.trim().split("\n");
      if (q)
        add(q.replace(/^(?:#{1,5}\s*|[问Q][:：]\s*)/i, ""), answer.join(" ").replace(/^[答A][:：]\s*/i, ""));
    }
  }
  if (!cards.length || cards.length > 30) throw Error("每次请导入 1 至 30 条问答。");
  return cards;
}
export default function KnowledgePage({ visible }: { visible: boolean }) {
  const [info, set] = useState<Info>(),
    [tab, choose] = useState(0),
    [card, edit] = useState<Card>(blank),
    [dirty, touch] = useState(false);
  const [base, revision] = useState(0),
    [search, find] = useState(""),
    [filter, select] = useState("全部"),
    [busy, wait] = useState(false);
  const [note, say] = useState(""),
    [error, warn] = useState(""),
    [imports, review] = useState<Card[]>([]);
  const [query, ask] = useState("泡袋怎么选尺寸？"),
    [group, room] = useState(1),
    [result, show] = useState<Result>();
  const input = useRef<HTMLInputElement>(null);
  const docs = (info?.documents || []).filter((d) => d.draft || d.live);
  const current = docs.find((d) => cardOf(d).id === card.id);
  function open(c: Card, version = info?.revision || 0) {
    edit(c);
    revision(version);
    touch(false);
    warn("");
    say("");
    choose(0);
  }
  function switchTo(c: Card) {
    if (!dirty || window.confirm("离开前放弃未保存的编辑？")) open(c);
  }
  function update(change: Partial<Card>) {
    edit((old) => ({ ...old, ...change }));
    touch(true);
    say("");
  }
  async function run(task: () => Promise<void>) {
    if (busy) return;
    wait(true);
    say("");
    warn("");
    try {
      await task();
    } catch (e) {
      warn(e instanceof Error ? e.message : "请求失败，请刷新核对。");
    } finally {
      wait(false);
    }
  }
  async function load(first = false) {
    const up = await api<Info>();
    set(up);
    if (first || (!dirty && base !== up.revision)) {
      const available = up.documents.filter((d) => d.draft || d.live);
      const selected = available.find((d) => cardOf(d).id === card.id) || available[0];
      open(selected ? cardOf(selected) : blank(), up.revision);
    }
  }
  useEffect(() => {
    void run(() => load(true));
  }, []);
  useEffect(() => {
    if (!visible || !info || busy) return;
    let live = true;
    const n = window.setInterval(() => {
      void api<Info>()
        .then((d) => {
          if (live) set(d);
        })
        .catch(() => {
          if (live) warn("连接中断，当前显示上次快照。");
        });
    }, 18000);
    return () => {
      live = false;
      clearInterval(n);
    };
  }, [visible, !!info, busy]);
  const live = docs.filter((d) => d.live && d.live.starts <= date() && d.live.expires >= date()).length;
  const pending = docs.filter((d) => d.draft).length;
  const online = info?.device.seen && info.now - info.device.seen < 45;
  const synced = online && info?.device.version === info?.digest;
  const stale = !!info && base !== info.revision;
  const title = card.title || "新建知识卡";
  const filtered = docs.filter(
    (d) =>
      (filter === "全部" ||
        (filter === "待审" && d.draft) ||
        (filter === "已发布" && d.live) ||
        (filter === "内部" && d.draft?.audience === "internal")) &&
      [cardOf(d).title, cardOf(d).sku, ...cardOf(d).aliases]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  function act(op: string, event?: string, id = card.id) {
    if (
      op !== "save" &&
      !confirm(
        op === "publish"
          ? "发布后，指定测试群的新提问可能触发自动回复。确认发布这份草稿？"
          : op === "withdraw"
            ? "确认立即撤回线上版本？原草稿仍会保留。"
            : op === "restore"
              ? "用历史内容替换该条目的草稿？需重新审核才能发布。"
              : "丢弃这份草稿？",
      )
    )
      return;
    void run(async () => {
      const changed = await api<{ key: string; revision: number }>({
        op,
        id,
        base: op === "restore" ? info?.revision : base,
        event,
        card: op === "save" ? card : undefined,
      });
      const up = await api<Info>();
      set(up);
      const doc = up.documents.find((d) => (d.draft || d.live) && cardOf(d).id === changed.key);
      open(doc ? cardOf(doc) : blank(), up.revision);
      select("全部");
      find("");
      say(actions[op] + "完成。" + (op === "publish" || op === "withdraw" ? "等待 B 回报当前版本。" : ""));
    });
  }
  function organize() {
    if (!confirm("仅向 MiMo 发送问题分类，生成一条可编辑的追问。不会发布或发送给客户。")) return;
    void run(async () => {
      const res = await api<{ topic: string; answer: string; provider: string }>({
        op: "organize",
        question: card.aliases[0] || card.title,
      });
      update({ topic: res.topic, answer: res.answer });
      say(res.provider + " 已生成草稿，请核实后保存。");
    });
  }
  const pages = ["知识卡", "问题归类", "试问", "版本记录"];
  const events = info?.events || [];
  const unique = (rows: typeof events) => new Set(rows.map((r) => r.g + "-" + r.case)).size;
  const counts = Object.keys(info?.topics || {})
    .map((k) => {
      const list = events.filter((e) => e.topics.includes(k));
      const gap = list.filter(
        (e) =>
          ["gap", "excluded", "expired", "conflict"].includes(e.route) ||
          (k === "other" && e.route === "model"),
      );
      return { k, n: unique(list), miss: unique(gap), rooms: new Set(list.map((e) => e.g)).size };
    })
    .filter((r) => r.n)
    .sort((a, b) => b.miss - a.miss || b.n - a.n);
  return (
    <section className="pkb">
      <header>
        <div>
          <h2>
            <BookOpen size={21} />
            北极星知识库
          </h2>
          <p>
            企微测试群　·　生效 {live}　/　草稿 {pending}　/　近 30 天咨询 {unique(events)}
          </p>
        </div>
        <div className="pk-row">
          <span className={"pk-chip " + (synced ? "ok" : "")}>
            {synced ? "B 已同步" : online ? "等待 B 加载" : "B 暂无回执"}
          </span>
          <button
            disabled={busy}
            onClick={() => void run(() => load())}
            title="刷新知识版本"
            aria-label="刷新知识版本"
          >
            <RefreshCw size={15} />
          </button>
          <input
            hidden
            ref={input}
            type="file"
            accept=".txt,.md,.csv"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              void run(async () => {
                if (f.size > 250000 || !/\.(txt|md|csv)$/i.test(f.name))
                  throw Error("请选择小于 250 KB 的 UTF-8 文本、Markdown 或 CSV 文件。");
                review(parseDocument(f.name, await f.text()));
              });
            }}
          />
          <button
            disabled={busy || dirty || !info}
            onClick={() => input.current?.click()}
            title="TXT、Markdown 或 CSV"
          >
            <FileUp size={15} />
            导入文档
          </button>
          <button className="pk-primary" disabled={busy || !info} onClick={() => switchTo(blank())}>
            <Plus size={16} />
            新建知识卡
          </button>
        </div>
      </header>
      <div className="pk-tabs">
        {pages.map((p, i) => (
          <button key={p} aria-pressed={tab === i} disabled={busy} onClick={() => choose(i)}>
            {p}
          </button>
        ))}
      </div>
      {(note || error || busy) && (
        <div className={error ? "pk-warn" : "pk-hint"} role="status">
          {busy ? "正在处理…" : error || note}
        </div>
      )}
      {stale && !busy && (
        <div className="pk-warn">
          知识库已有新版本，请复制未保存的内容后重新载入。{" "}
          <button
            onClick={() => {
              if (confirm("重新读取最新版本？未保存的内容将被替换。")) void run(() => load(true));
            }}
          >
            重新载入
          </button>
        </div>
      )}
      {imports.length > 0 && (
        <article>
          <h3>待导入 {imports.length} 条</h3>
          <p>导入后只保存内部草稿，需逐条核实并改为对外可见才能发布。</p>
          <div className="pk-import">
            {imports.map((c, i) => (
              <p key={i}>
                <b>{c.title}</b>　{c.answer}
              </p>
            ))}
          </div>
          <div className="pk-row">
            <button disabled={busy} onClick={() => review([])}>
              取消
            </button>
            <button
              className="pk-primary"
              disabled={busy || stale || dirty}
              onClick={() =>
                void run(async () => {
                  let v = base,
                    last = "";
                  for (const c of imports) {
                    const r = await api<{ revision: number; key: string }>({
                      op: "save",
                      base: v,
                      card: c,
                      id: "",
                    });
                    v = r.revision;
                    revision(v);
                    last = r.key;
                    review((old) => old.slice(1));
                  }
                  const up = await api<Info>();
                  set(up);
                  open(cardOf(up.documents.find((d) => d.draft?.id === last)!), up.revision);
                  select("全部");
                  find("");
                  say("文档已导入内部草稿。");
                })
              }
            >
              保存为内部草稿
            </button>
          </div>
        </article>
      )}
      {info && tab === 0 && (
        <div className="pk-grid">
          <aside>
            <div className="pk-search">
              <Search size={16} />
              <input
                aria-label="搜索知识卡"
                placeholder="搜索标题、问法、款号"
                value={search}
                onChange={(e) => find(e.target.value)}
              />
            </div>
            <div className="pk-filters">
              {["全部", "待审", "已发布", "内部"].map((x) => (
                <button key={x} aria-pressed={filter === x} onClick={() => select(x)}>
                  {x}
                </button>
              ))}
            </div>
            <div className="pk-list">
              {filtered.map((d) => {
                const c = cardOf(d);
                return (
                  <button
                    disabled={busy}
                    key={c.id}
                    aria-pressed={card.id === c.id}
                    onClick={() => switchTo(c)}
                  >
                    <span>
                      <strong>{c.title}</strong>
                      <small>
                        {info.topics[c.topic]} · {c.aliases.length} 个问法 · {stateOf(d)}
                      </small>
                    </span>
                    <ChevronRight size={15} />
                  </button>
                );
              })}
              {!filtered.length && <p>没有匹配的条目</p>}
            </div>
            <details>
              <summary>导入格式</summary>
              <p>
                UTF-8 的 TXT 或 Markdown，首行问题、下一行回答，空行分隔。CSV 两列，问题和回答。每次最多 30
                条。
              </p>
            </details>
          </aside>
          <article>
            <div className="pk-between">
              <h3>{title}</h3>
              <span className="pk-chip">
                {dirty ? "未保存" : current ? stateOf(current) : "新建"} · v{card.revision}
              </span>
            </div>
            <fieldset disabled={busy}>
              <label>
                标题
                <input
                  value={card.title}
                  maxLength={70}
                  onChange={(e) => update({ title: e.target.value })}
                  placeholder="例：泡袋怎么选尺寸"
                />
              </label>
              <div className="pk-pair">
                <label>
                  知识分类
                  <select value={card.topic} onChange={(e) => update({ topic: e.target.value })}>
                    {Object.entries(info.topics).map(([k, t]) => (
                      <option key={k} value={k}>
                        {t}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  可见范围
                  <select value={card.audience} onChange={(e) => update({ audience: e.target.value })}>
                    <option value="internal">仅后台内部</option>
                    <option value="external">可审核后对外</option>
                  </select>
                </label>
              </div>
              <label>
                客户问法 <small>每行一个</small>
                <textarea
                  rows={3}
                  value={card.aliases.join("\n")}
                  onChange={(e) => update({ aliases: split(e.target.value) })}
                />
              </label>
              <div className="pk-between">
                <b>
                  标准回复 <small>对外限 6 至 40 个中文字符</small>
                </b>
                <button disabled={!(card.title || card.aliases[0])} onClick={organize}>
                  <Sparkles size={14} />
                  AI 整理追问
                </button>
              </div>
              <textarea
                aria-label="标准回复"
                maxLength={480}
                rows={2}
                value={card.answer}
                onChange={(e) => update({ answer: e.target.value })}
                placeholder="输入经过核实的标准回复"
              />
              {current?.live && (current.draft || dirty) && (
                <p className="pk-hint">
                  当前线上 v{current.live.revision}　{current.live.answer}
                </p>
              )}
              <label>
                资料来源
                <input
                  value={card.source}
                  maxLength={120}
                  placeholder="内部核实依据，仅管理员可见"
                  onChange={(e) => update({ source: e.target.value })}
                />
              </label>
              <div className="pk-row">
                <b>生效群</b>
                {[1, 2, 3].map((g) => (
                  <label key={g}>
                    <input
                      type="checkbox"
                      checked={card.groups.includes(g)}
                      onChange={(e) =>
                        update({
                          groups: e.target.checked ? [...card.groups, g] : card.groups.filter((n) => n !== g),
                        })
                      }
                    />
                    测试群 {g}
                  </label>
                ))}
              </div>
              <details>
                <summary>款号、例外条件和有效期　·　{card.expires} 到期</summary>
                <div className="pk-pair">
                  <label>
                    指定款号
                    <input
                      placeholder="留空表示通用"
                      value={card.sku}
                      onChange={(e) => update({ sku: e.target.value.toUpperCase() })}
                    />
                  </label>
                  <label>
                    排除词
                    <input
                      value={card.exclude.join("|")}
                      placeholder="多个词用 | 分隔"
                      onChange={(e) => update({ exclude: split(e.target.value) })}
                    />
                  </label>
                  <label>
                    生效日期
                    <input
                      type="date"
                      value={card.starts}
                      onChange={(e) => update({ starts: e.target.value })}
                    />
                  </label>
                  <label>
                    复核截止
                    <input
                      type="date"
                      value={card.expires}
                      onChange={(e) => update({ expires: e.target.value })}
                    />
                  </label>
                </div>
              </details>
              <div className="pk-row pk-actions">
                <button className="pk-primary" onClick={() => act("save")} disabled={!dirty || stale}>
                  保存草稿
                </button>
                {current?.draft && (
                  <>
                    <button
                      disabled={
                        dirty || stale || card.audience !== "external" || !info.editable.includes(card.topic)
                      }
                      onClick={() => act("publish")}
                    >
                      <CheckCircle2 size={15} />
                      审核发布
                    </button>
                    <button disabled={dirty || stale} onClick={() => act("discard")}>
                      丢弃草稿
                    </button>
                  </>
                )}
                {current?.live && (
                  <button className="pk-danger" disabled={stale || dirty} onClick={() => act("withdraw")}>
                    撤回线上版
                  </button>
                )}
              </div>
            </fieldset>
          </article>
        </div>
      )}
      {info && tab === 1 && (
        <article>
          <h3>
            <MessageCircleQuestion size={18} />
            客户提问
          </h3>
          <p>
            最近 500 条归类记录，最多保留 30
            天。一个问题可命中多个分类，总量按群和咨询编号去重。仅统计新版上线后的提问。
          </p>
          {!events.length && (
            <div className="pk-empty">等待 B 回传第一条新提问。可以先到「试问」验证匹配。</div>
          )}
          {counts.map((x) => (
            <div className="pk-between pk-entry" key={x.k}>
              <b>{info.topics[x.k]}</b>
              <span>
                {x.n} 次咨询　{x.rooms} 个群　缺口 {x.miss}
              </span>
              {info.editable.includes(x.k) && (
                <button
                  disabled={busy}
                  onClick={() =>
                    switchTo({
                      ...blank(),
                      title: info.topics[x.k] + "常见问题",
                      topic: x.k,
                      source: "测试群问题归类",
                      audience: "internal",
                    })
                  }
                >
                  建候选
                </button>
              )}
            </div>
          ))}
          {events.slice(0, 50).map((e) => (
            <div key={e.g + e.case + e.at + e.variant} className="pk-entry">
              <small>
                {stamp(e.at)} · 测试群 {e.g}
              </small>
              　{e.topics.map((k) => info.topics[k]).join(" / ")}　{e.sku}　{routes[e.route]}{" "}
              {e.topicId && e.topicId + " v" + e.revision}
            </div>
          ))}
        </article>
      )}
      {info && tab === 2 && (
        <article>
          <h3>试问已发布知识</h3>
          <p>只验证分类和匹配，不调用模型、不查询真实库存、不发送消息。</p>
          <div className="pk-row">
            <select aria-label="试问群" value={group} onChange={(e) => room(+e.target.value)}>
              {[1, 2, 3].map((g) => (
                <option key={g} value={g}>
                  测试群 {g}
                </option>
              ))}
            </select>
            <input
              aria-label="试问内容"
              value={query}
              maxLength={350}
              onChange={(e) => ask(e.target.value)}
            />
            <button
              disabled={busy || !query}
              className="pk-primary"
              onClick={() =>
                void run(async () => show(await api<Result>({ op: "test", question: query, group })))
              }
            >
              <Send size={15} />
              检查匹配
            </button>
          </div>
          {result && (
            <div className="pk-hint">
              <b>
                {routes[result.route]}　{result.facts.topics.map((k) => info.topics[k]).join(" / ")}
              </b>
              <p>
                {result.facts.sku} {result.facts.grams ? result.facts.grams + "克" : ""} {result.facts.qty}
              </p>
              {result.match && (
                <>
                  <h3>{result.match.answer}</h3>
                  <p>
                    {result.match.title} · v{result.match.revision} · {result.match.source}
                  </p>
                </>
              )}
            </div>
          )}
        </article>
      )}
      {info && tab === 3 && (
        <article>
          <h3>
            <History size={18} />
            最近 80 次操作
          </h3>
          {!info.changes.length && <p>本知识库尚无人工编辑记录。</p>}
          {info.changes.map((r) => (
            <div className="pk-entry" key={r.event}>
              <div className="pk-between">
                <b>
                  {r.card.title} · v{r.card.revision}
                </b>
                <small>
                  {stamp(r.at)}　管理员 #{r.actor}　{actions[r.op]}
                </small>
              </div>
              <p>{r.card.answer}</p>
              <button disabled={busy || dirty} onClick={() => act("restore", r.event, r.key)}>
                恢复为草稿
              </button>
            </div>
          ))}
        </article>
      )}
    </section>
  );
}
