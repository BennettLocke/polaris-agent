import { lazy, Suspense, useEffect, useState } from "react";
import { Monitor, History, Link2, Pause, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { PurchaseContent } from "./PurchasePage";
import "./polaris.css";
import "./knowledge.css";

type NotifyDevice = import("./PurchasePage").Data["device"] & { station?: string };
type Rule = { station: string; revision: number; minutes: number; paused: number };
type Device = Rule & {
  local_pause: number;
  seen: number;
  applied: number;
  applied_at: number;
  desktop: string;
  version: string;
  waiting: number;
  previews: number;
  revoked: number;
  error: string;
};
type Change = Rule & { stamp: number; actor: number };
type Summary = { devices: Device[]; now: number; history: Change[] };
const when = (v: number) => (v ? new Date(v * 1000).toLocaleString("zh-CN", { hour12: false }) : "尚无记录");
async function api<T>(path: string, body?: object): Promise<T> {
  const res = await fetch("/api/polaris/" + path, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "X-Polaris-Admin": "1", "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(9000),
  });
  if (!res.ok)
    throw new Error(
      res.status === 409
        ? "配置已被更改，请重新查看最新版本。"
        : res.status === 403
          ? "仅网站管理员可以管理设备，请重新登录。"
          : "服务暂时不可用，请稍后刷新。"
    );
  return res.json();
}

type Build = { build: string; version: string; sha256: string; size: number };
type Runtime = { station: string; active: string; previous: string; seen: number; busy: string };
type Deployment = {
  job: string;
  station: string;
  actor: number;
  origin: string;
  target: string;
  action: string;
  phase: string;
  reason: string;
  changed: number;
};
type Catalog = { stations: Runtime[]; releases: Build[]; history: Deployment[]; now: number };
const phases: Record<string, string> = {
  queued: "等待设备接收",
  download: "下载并验签",
  verified: "已验签，正在备份和切换",
  backup: "正在备份",
  switching: "正在切换",
  checking: "正在检查服务",
  done: "已完成",
  failed: "未完成",
  reverted: "已自动恢复原版",
};
const reasons: Record<string, string> = {
  network: "下载失败",
  signature: "签名不符",
  integrity: "文件校验失败",
  environment: "依赖不兼容或磁盘空间不足",
  preflight: "运行或数据检查失败",
  busy: "服务忙",
  backup: "备份未通过",
  state: "当前版本已变更",
  health: "启动检查未通过",
  interrupted: "切换意外中断",
  expired: "排队超时",
  cancelled: "管理员取消",
  authorization: "授权确认失败",
};
function Versions({
  station,
  info,
  disabled,
  save,
}: {
  station: string;
  info: Catalog | null;
  disabled: boolean;
  save: (path: string, body: object) => Promise<void>;
}) {
  const [pick, setPick] = useState("");
  const r = info?.stations.find((v) => v.station === station);
  if (!info || !r) return <p>更新服务暂未连接，客服规则可单独管理。</p>;
  const find = (id: string) => info.releases.find((b) => b.build === id);
  const label = (id: string) => (find(id) ? "v" + find(id)?.version : id.slice(0, 10));
  const current = find(r.active);
  const previous = find(r.previous);
  const compare = (a: Build, b: Build) => a.version.localeCompare(b.version, "en", { numeric: true });
  const choices = current
    ? info.releases.filter((b) => compare(b, current) > 0).sort((a, b) => compare(b, a))
    : [];
  const target = choices.find((b) => b.build === pick) ?? choices[0];
  const back = current && previous && compare(previous, current) < 0 ? previous : undefined;
  const jobs = info.history.filter((j) => j.station === station);
  const busy = jobs.find((j) => j.job === r.busy);
  const offline = info.now - r.seen > 45;
  const blocked = disabled || offline || !!r.busy;
  function submit(action: "update" | "rollback", to: Build) {
    if (!r || blocked) return;
    const verb = action === "update" ? "在线更新" : "回退";
    if (
      window.confirm(
        "站点 " +
          station +
          " · " +
          verb +
          "\n" +
          label(r.active) +
          " → v" +
          to.version +
          "（" +
          to.build.slice(0, 10) +
          "）\n将短暂停止接收、备份并检查服务。保留当前数据和规则。确认继续？"
      )
    )
      void save("deploy", { station, action, active: r.active, target: to.build });
  }
  return (
    <section className="pl-versions">
      <div className="pl-line">
        <h3>版本管理</h3>
        <span className={offline || r.busy ? "pl-warn" : "pl-green"} role="status">
          {offline ? "更新服务离线" : r.busy ? phases[busy?.phase || "queued"] : "更新服务在线"}
        </span>
      </div>
      <p>
        运行中 <b>{label(r.active)}</b> · {r.active.slice(0, 10)}　上次连接 {when(r.seen)}
      </p>
      <div className="pl-line">
        {target ? (
          <div className="pl-line">
            <select
              aria-label="选择目标版本"
              value={target.build}
              disabled={blocked}
              onChange={(e) => setPick(e.target.value)}
            >
              {choices.map((c) => (
                <option key={c.build} value={c.build}>
                  v{c.version} · {c.build.slice(0, 10)}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="pl-primary"
              disabled={blocked}
              onClick={() => submit("update", target)}
            >
              在线更新
            </button>
          </div>
        ) : (
          <p>{current ? "已是最新发布版本" : "未找到当前版本的签名包，暂不可切换"}</p>
        )}
        {back && (
          <button
            type="button"
            className="pl-danger"
            disabled={blocked}
            onClick={() => submit("rollback", back)}
          >
            回退到 v{back.version}
          </button>
        )}
        {busy?.phase === "queued" && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => void save("cancel-deploy", { station, job: busy.job })}
          >
            取消排队
          </button>
        )}
      </div>
      <p>设备验签后短暂停机并备份，启动检查失败时自动恢复。回退仅切换程序，保留最新数据。</p>
      {jobs.slice(0, 4).map((j) => (
        <div key={j.job} className="pl-deploy">
          <span>
            {j.action === "rollback" ? "回退" : "更新"}　{label(j.origin)} → {label(j.target)}
          </span>
          <small>
            {when(j.changed)} · 管理员 #{j.actor}
          </small>
          <b>
            {phases[j.phase]}
            {j.reason ? " · " + (reasons[j.reason] || "请检查设备") : ""}
          </b>
        </div>
      ))}
    </section>
  );
}

function DevicePanel({
  device: d,
  history,
  now,
  save,
  active,
  info,
  notify,
}: {
  notify?: NotifyDevice;
  device: Device;
  history: Change[];
  now: number;
  save: (path: string, body: object) => Promise<void>;
  active: boolean;
  info: Catalog | null;
}) {
  const [draft, setDraft] = useState<{ value: string; base: number } | null>(null);
  const minutes = draft?.value ?? String(d.minutes);
  const base = draft?.base ?? d.revision;
  const stale = base !== d.revision;
  const dirty = String(d.minutes) !== minutes;
  const online = d.seen > 0 && now - d.seen <= 45;
  const valid = Number.isInteger(+minutes) && +minutes >= 1 && +minutes <= 120;
  const paused = !!d.paused;
  const version = notify?.client_version || d.version;
  function change(m: number, p: boolean) {
    if (
      !window.confirm(
        "站点 " +
          d.station +
          " · 新问题等待 " +
          m +
          " 分钟，网站" +
          (p ? "暂停" : "允许模拟演练") +
          "。确认发布？"
      )
    )
      return;
    void save("rules", { station: d.station, minutes: m, paused: p, base_revision: d.revision });
  }
  return (
    <article className="pl-card">
      <div className="pl-line">
        <h2>
          <Monitor size={18} />
          站点 {d.station}
        </h2>
        <div className="pl-line">
          <span className={online ? "pl-green" : "pl-warn"}>{online ? "在线" : "离线"}</span>
          <button
            type="button"
            disabled={active}
            className={paused ? "" : "pl-danger"}
            onClick={() => change(d.minutes, !paused)}
          >
            {paused ? <Play size={14} /> : <Pause size={14} />}
            {paused ? "解除网站暂停" : "网站暂停"}
          </button>
        </div>
      </div>
      <div className="pl-grid">
        <div>
          <small>应用版本</small>
          <strong>{version ? "v" + version : "等待首次连接"}</strong>
        </div>
        <div>
          <small>员工桌面</small>
          <strong>
            {!online
              ? "状态未知"
              : d.desktop === "online"
                ? "应用已打开"
                : d.desktop === "locked"
                  ? "已锁屏"
                  : "未打开"}
          </strong>
        </div>
        <div>
          <small>网站规则</small>
          <strong>
            第 {d.revision} 版 · {paused ? "暂停" : "允许"}
          </strong>
        </div>
        <div>
          <small>设备回执</small>
          <strong>
            {d.error ? "应用失败" : d.applied === d.revision ? "已生效" : "待同步"} · 第 {d.applied} 版
          </strong>
        </div>
      </div>
      {!!d.local_pause && (
        <p className="pl-alert">本机已暂停，只能在 B 电脑解除。网站恢复不会解除本机暂停。</p>
      )}
      {!!d.error && (
        <p className="pl-alert">
          {d.error === "invalid"
            ? "规则校验失败，已保留上个可用版本。"
            : "请检查 B 电脑的凭据或本机存储。"}
        </p>
      )}
      <p>
        最近心跳 {when(d.seen)}　·　规则回执 {when(d.applied_at)}
      </p>
      <p>
        模拟会话等待 {d.waiting} 条　·　待确认预览 {d.previews} 条
      </p>
      <div className="pl-divider" />
      <Versions station={d.station} info={info} disabled={active || !online} save={save} />
      <div className="pl-divider" />
      <h3>客服规则</h3>
      <div className="pl-line">
        <label className="pl-inline-field">
          无人接待时等待{" "}
          <input
            aria-label="等待分钟"
            type="number"
            min="1"
            max="120"
            value={minutes}
            onChange={(e) => setDraft({ value: e.target.value, base })}
          />{" "}
          分钟
        </label>
        <button
          type="button"
          className="pl-primary"
          disabled={active || !valid || stale || !dirty}
          onClick={() => change(+minutes, paused)}
        >
          发布规则
        </button>
      </div>
      <p>仅影响新提问。已有倒计时保持原截止时间，员工先答会取消等待。</p>
      {stale && (
        <div className="pl-line pl-alert">
          网站已更新至第 {d.revision} 版（{d.minutes} 分钟）
          <button
            type="button"
            onClick={() => {
              setDraft(null);
            }}
          >
            载入最新版
          </button>
        </div>
      )}
      {!valid && <p className="pl-alert">请输入 1 至 120 的整数。</p>}
      <div className="pl-divider" />
      <h3>
        <History size={16} />
        发布记录
      </h3>
      {history.slice(0, 5).map((h) => (
        <div key={h.revision} className="pl-record">
          <b>第 {h.revision} 版</b>
          <span>
            {h.minutes} 分钟 · {h.paused ? "暂停" : "允许"}
          </span>
          <small>
            {when(h.stamp)} · {h.actor ? "管理员 #" + h.actor : "部署"}
          </small>
          {h.revision !== d.revision && (
            <button
              type="button"
              disabled={active || stale}
              onClick={() => change(h.minutes, !!h.paused)}
            >
              按此版发布
            </button>
          )}
        </div>
      ))}
      <details>
        <summary>设备授权管理</summary>
        <p>吊销后设备将停止接收设置，本机模拟数据保留。</p>
        <button
          type="button"
          className="pl-danger"
          disabled={active}
          onClick={() => {
            if (window.confirm("确认吊销站点 " + d.station + " 的授权？"))
              void save("revoke", { station: d.station });
          }}
        >
          吊销设备
        </button>
      </details>
    </article>
  );
}

const KnowledgePage = lazy(() => import("./KnowledgePage"));
const sections = [
  { id: 0, hash: "#purchase", label: "消息队列" },
  { id: 5, hash: "#uv", label: "UV 定时提醒" },
  { id: 9, hash: "#bag-silkscreen", label: "提袋丝印定时提醒" },
  { id: 10, hash: "#qianniu-print", label: "千牛清单" },
  { id: 6, hash: "#devices", label: "设备与规则" },
  { id: 8, hash: "#knowledge", label: "知识库" },
] as const;

function currentSection() {
  return sections.find((section) => section.hash === location.hash)?.id ?? 0;
}

export function PolarisPage({ visible = true }: { visible?: boolean } = {}) {
  const [tab, setTab] = useState<number>(currentSection);
  const [seen, setSeen] = useState(tab === 8);
  const [busy, setBusy] = useState(false);
  const knowledge = tab === 8;
  function show(id: number) {
    if (busy) return;
    setTab(id);
    if (id === 8) setSeen(true);
    const section = sections.find((s) => s.id === id) ?? sections[0];
    window.history.replaceState(
      window.history.state,
      "",
      location.pathname + location.search + section.hash
    );
  }
  useEffect(() => {
    function followHash() {
      const id = currentSection();
      if (id === 8) setSeen(true);
      setTab(id);
    }
    window.addEventListener("hashchange", followHash);
    return () => window.removeEventListener("hashchange", followHash);
  }, []);
  return (
    <div className="pl-shell">
      <nav className="pk-navigation sj-tabs-list" aria-label="北极星管理">
        {sections.map((s) => (
          <button
            key={s.id}
            type="button"
            className="sj-tabs-trigger"
            data-state={tab === s.id ? "active" : "inactive"}
            disabled={busy}
            aria-pressed={tab === s.id}
            onClick={() => show(s.id)}
          >
            {s.label}
          </button>
        ))}
      </nav>
      <div hidden={knowledge}>
        <PurchaseContent
          visible={visible && !knowledge}
          tab={tab}
          view={show}
          setBusy={setBusy}
          management={(notify) => <DeviceManagement notify={notify} />}
        />
      </div>
      {seen && (
        <div hidden={!knowledge} className="pl-knowledge">
          <Suspense fallback={<p className="pl-loading">正在加载知识库…</p>}>
            <KnowledgePage visible={visible && knowledge} />
          </Suspense>
        </div>
      )}
    </div>
  );
}

function DeviceManagement({ notify }: { notify?: NotifyDevice }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Summary | null>(null);
  const [info, setInfo] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [stamp, setStamp] = useState<Record<string, number>>({});
  useEffect(() => {
    if (!open) return;
    let live = true,
      timer = 0;
    async function read() {
      try {
        const s = await api<Summary>("overview");
        if (live) {
          setData(s);
          setError("");
        }
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "请求失败");
      }
      if (!live) return;
      try {
        const versions = await api<Catalog>("releases");
        if (live) setInfo(versions);
      } catch {
        if (live) setInfo(null);
      }
      if (live) timer = window.setTimeout(read, 5000);
    }
    void read();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [refresh, open]);
  useEffect(() => {
    if (!code) return;
    const t = window.setTimeout(() => setCode(""), 300000);
    return () => window.clearTimeout(t);
  }, [code]);
  async function save(path: string, body: object) {
    setBusy(true);
    try {
      const r = await api<{ code?: string }>(path, body);
      setCode(r.code || "");
      if (path === "rules" && "station" in body) {
        const id = String(body.station);
        setStamp((n) => ({ ...n, [id]: (n[id] || 0) + 1 }));
      }
      setRefresh((n) => n + 1);
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "操作失败");
      setRefresh((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }
  const devices = data?.devices.filter((d) => !d.revoked);
  return (
    <details className="pl-management" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <ShieldCheck size={16} />
        设备管理
        <span>配对、版本更新、客服规则与授权</span>
      </summary>
      <section className="pl-main">
        <div className="pl-line">
          <button type="button" onClick={() => setRefresh((n) => n + 1)}>
            <RefreshCw size={14} />
            刷新
          </button>
          <button
            type="button"
            className="pl-primary"
            disabled={busy || !!error}
            onClick={() => void save("codes", {})}
          >
            <Link2 size={15} />
            配对设备
          </button>
        </div>
        {code && (
          <div className="pl-card">
            <b>5 分钟内在 B 电脑输入一次性配对码</b>
            <div className="pl-line">
              <code>{code}</code>
              <button type="button" onClick={() => setCode("")}>
                隐藏
              </button>
            </div>
          </div>
        )}
        {error ? (
          <div className="pl-card pl-alert" role="alert">
            {error}
          </div>
        ) : !data ? (
          <p>正在读取设备…</p>
        ) : devices?.length ? (
          devices.map((d) => (
            <DevicePanel
              notify={notify?.station === d.station ? notify : undefined}
              key={d.station + "-" + (stamp[d.station] || 0)}
              device={d}
              info={info}
              active={busy}
              save={save}
              now={data.now}
              history={data.history.filter((h) => h.station === d.station)}
            />
          ))
        ) : (
          <div className="pl-card">尚未连接设备，请先生成配对码。</div>
        )}
      </section>
    </details>
  );
}
