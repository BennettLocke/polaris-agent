import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Monitor, Check, ChevronDown, Pause, Play, RefreshCw, Search, TriangleAlert } from "lucide-react";
import Suppliers, { type Pilot } from "./PurchaseParallel";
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
type Part = { qianniu?:object; id: string; room: number; vendor: number; text: string; center31?:{group:string}; supplier?:{group:string}; work_reminder?:{qianniu_print?:object;bag_silkscreen?:true;group:string;slot:string;date:string;formal:boolean;is_test:boolean}; channel_reply?:{group:string;formal:boolean;denied:boolean}; ref: string; kind: string };
type Problem = { title:string; reason:string; action:string; code:string };
type Job = {
  resubmitted?:number;
  problem?:Problem;
  target?:string;
  grant_at?:number;
  id: string;
  batch: string;
  ord: string;
  tag: string;
  editorSince?:number;
  editorDue?:number;
  editorClosed?:number;
  editorAttempt?:number;
  editorKind?:string;
  rev: number;
  created: number;
  updated: number;
  until: number;
  state: string;
  data: Part;
  reason: string;
};
type Rules = {sent:boolean; posted:boolean; issue:boolean; style:string; revision:number};
type Fault={jobId?:string; history?:boolean;problem?:Problem;id:string;revision:number;created:number;updated:number;reason:string;state:string;ref:string;
  title:string;color:string;qty:string;warehouse:string;vendor:number;delivery:string;retry:boolean;jobState:string;demo:boolean};
type Center = {cases:Fault[];openCount:number;faultTypes:string[];group:string; rules: Rules;
  trial:{manual?:string;count?:number;gap?:number;room?:string;ref?:string;until?:number};
  errors:{ref:string;reason:string;created:number}[]};
type Report33={day:string;at:number;sent:number;waiting:number;failed:number;missing:number;mismatch:number;duplicate:number;total:number;notices:number;excluded:number};
type Assurance33={layoutProblem?:Problem|null;daily:boolean;today:string;reports:Report33[];last:{state?:string;updated?:number};retry:number;alert:string;since:number;auditOK:boolean};
type ReminderSlotKey = "evening" | "night" | "morning";
type ReminderSlotCfg = { enabled: boolean; time: string; skip_zero: boolean };
type ReminderConfig = {
  enabled: boolean;
  target_group: string;
  formal: boolean;
  proved: boolean;
  pending: string;
  room: number;
  room_revision: number;
  scope: "all" | "exclude_screen_print" | "uv_only" | "bag_only";
  max_items: number;
  day_mode: "daily" | "workdays";
  skip: string[];
  slots: Record<ReminderSlotKey, ReminderSlotCfg>;
  revision: number;
};
type ReminderRun = {
  id: string;
  bizDate: string;
  slot: ReminderSlotKey;
  isTest: boolean;
  targetGroup: string;
  scope: string;
  status: string;
  itemCount: number;
  attempts: number;
  nextRetryAt: number;
  jobId: string;
  jobState: string;
  jobReason: string;
  previewText: string;
  error: string;
  createdAt: number;
  updatedAt: number;
};
type WorkReminderState = {
  binding?:"test"|"verified"|"pending"|"invalid";
  config: ReminderConfig;
  env: { urlConfigured: boolean; tokenConfigured: boolean; ready: boolean };
  runs: ReminderRun[];
};
type Channel38Config = {
  enabled: boolean;
  rooms: number[];
  bot_names: string[];
  revision: number;
};
type Channel38Run = {
  id: string;
  room: number;
  group: string;
  sender: string;
  content: string;
  status: string;
  denied: boolean;
  reason: string;
  elapsedMs: number;
  replyText: string;
  jobId: string;
  jobState: string;
  jobReason: string;
  error: string;
  createdAt: number;
  updatedAt: number;
};
type Channel38State = {
  config: Channel38Config;
  activeRooms: number[];
  env: { urlConfigured: boolean; tokenConfigured: boolean; ready: boolean };
  runs: Channel38Run[];
};
export type Data = {
  week34?:Week34;
  learning35?:Learning35;
  assurance:Assurance33;
  duty:Shift;
  discovery:Directory25;
  workReminder?:WorkReminderState;
  bagReminder?:WorkReminderState;
  qianniuPrintReminder?:PrintState;
  channel38?:Channel38State;
  center: Center;
  parallel: Pilot;
  rooms: Room[];
  vendors: Record<number, string>;
  base: number;
  paused: boolean;
  now: number;
  device: { client_version?:string; latest_release_version?:string; last_seen_at?:number; polling?:boolean;
    incidents?:{at:number;room:number;problem:Problem}[]; online_status?:string; desk?:string; active_rules?:{section:string;name:string;value:string;state:string}[]; at?: number; version?: string; reminderCycle?: boolean; bagSilkscreenReminder?: boolean; qianniuPrintReminder?:boolean; channel38?: boolean; health33?:{layout?:{reason:"window"|"composer"|"tripped";mask:number;failures:number};v?:string;age?:number;pending?:number;restarts?:number;uptime?:number} };
  jobs: Job[];
  today:{total:number;sent:number;waiting:number;review:number;failed:number};
};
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
async function request<T>(body?: object): Promise<T> {
  const payload = body ? JSON.stringify(body) : undefined;
  // Only the global staff list may exceed 8 KiB (server limit: 512 KiB).
  const big = !!body && ["learning35","staff35"].includes((body as {op?:string}).op||"");
  if (payload && new TextEncoder().encode(payload).length > (big ? 500000 : 8050)) throw Error(big ? "名单过长，请分批保存" : "选择过多，请精简后重试");
  const r = await fetch("/api/polaris/purchase", {
    method: body ? "POST" : "GET",
    body: payload,
    headers: { "Content-Type": "application/json", "X-Polaris-Admin": "1" },
    credentials: "same-origin",
    cache: "no-store",
    signal: AbortSignal.timeout((body as {op?:string} | undefined)?.op==="qianniuPrintTest" ? 35000 : 12000),
  });
  const v = await r.json().catch(() => null);
  if (!r.ok || !v) throw Error(v?.error || "无法核实操作结果，请刷新通知记录。");
  return v;
}
type DutyConfig={revision:number;enabled:boolean;start:string;end:string;style:string;rooms:number[];skip:string[];trial:number;testRoom?:number};
type Shift={wait:number;config:DutyConfig;rooms:number[];templates:Record<string,Record<string,string>>;active:boolean;trial:boolean;phase:string;
  rows:Record<string,{state:string;due:number;alertRef?:string;replyRef?:string}>;desktop:{status?:string;room?:number;at?:number}};
const deskStates:Record<string,string>={
  locked:"桌面已锁定，解锁后自动恢复",background:"企微在后台，等待空闲恢复",missing:"请登录并打开企微",
  minimized:"企微已最小化",restoring:"正在恢复企微",multiple:"请只保留一个企微主窗口",scale:"请使用 100% 缩放",
  busy:"正在清理输入框",title:"等待识别群聊，请保持企微在已确认的群聊",layout:"企微布局异常，请检查窗口与聊天页面",ready:"企微正在观察",input:"等待空闲",
  draft:"输入框非空，准备清理",stopped:"B 已停止",blocked:"请检查 B 提示",waiting:"正在复核",scroll:"请回到聊天底部",unknown:"等待桌面状态",
  wecom_restore_failed:"企微窗口恢复失败，正在重试",composer_not_visible:"未检测到输入框，请切回可发言群并清除底部遮挡",editor_clear_failed:"输入框清空失败，正在重试",
};
const editorFaults:Record<string,string>={
  draft_ocr_mismatch:"草稿核验未通过",
  send_failed:"发送前检查未通过",
  editor_busy:"输入框占用",
  wecom_restore_failed:"企微窗口恢复失败",
  composer_not_visible:"未检测到输入框",
  editor_clear_failed:"输入框清空失败",
  ambiguous:"发送结果待自动回读",
  suspected:"疑似已发送，需核对",
  history_gap:"聊天历史不足，需核对",
};
type Seen25={room:number;name:string;mode:string;revision:number;staff?:string[];first:number;duty:boolean;
  proof?:string;badge?:number;checked?:number;latest?:number;status?:string;unread?:boolean;bursts?:number};
type Directory25={groups:Seen25[];scan:{at?:number;dots?:number;nav?:{direct:number;unknown:number;paused:number;detail:[number,string,string,number][]};other?:number;skipped?:number;total?:number;page?:number;full?:boolean}};
const when25=(t?:number)=>t?stamp(t):"—";

export type Save=(body:object,notice:string,question?:string)=>Promise<boolean>;
export type PanelProps={data:Data;save:Save;busy:boolean};
const tools=["进货管理","内部通知","群聊与值班","异常处理","进货对账"];
const roomName=(d:Data,n:number)=>d.discovery.groups.find(g=>g.room===n)?.name||d.rooms[n-1]?.name||"群名待核对";
const label=(s:string)=>states[s]||s;
const target=(d:Data,j:Job)=>j.target||j.data.center31?.group||j.data.supplier?.group||j.data.work_reminder?.group||j.data.channel_reply?.group||(j.data.room===4?d.center.group:roomName(d,j.data.room));
const short=(s:number)=>stamp(s).replace(/^\d{4}[/.-]/,"");
// Hosts that mount the standalone purchase route share the same navigation shell.
const Standalone = lazy(async()=>({default:(await import("./PolarisPage")).PolarisPage}));
export default function PurchasePage({visible=true}:{visible?:boolean}){
  return <Suspense fallback={<p>正在加载…</p>}><Standalone visible={visible}/></Suspense>;
}

type ContentProps={
  visible:boolean;
  tab:number;
  view:(id:number)=>void;
  setBusy:(value:boolean)=>void;
  management:(device?:Data["device"])=>ReactNode;
};
export function PurchaseContent({visible,tab,view,setBusy,management}:ContentProps){
  const [data,set]=useState<Data>(), [vendor,select]=useState(0);
  const [busy,wait]=useState(false),[error,warn]=useState(""),[info,say]=useState("");
  useEffect(()=>setBusy(busy),[busy,setBusy]);
  useEffect(()=>{say("");warn("")},[tab]);
  const gen=useRef(0);
  const [fetchError,setFetchError]=useState("");
  async function refresh(){
    const mine=++gen.current;
    try{const d=await request<Data>(); if(gen.current===mine){set(d);setFetchError("")}}
    catch(e){if(gen.current===mine)setFetchError(String((e as Error).message))}
  }
  useEffect(()=>{
    if(!visible||busy)return;
    void refresh();
    const t=window.setInterval(refresh,8000);
    return ()=>{gen.current++;clearInterval(t)}
  },[visible,busy]);
  useEffect(()=>{if(!info)return;const t=setTimeout(()=>say(""),5000);return ()=>clearTimeout(t)},[info]);
  function go(t:number,id=0){if(busy)return;select(id);view(t);say("");warn("")}
  const save:Save=async(body,notice,question)=>{
    if(busy||(question&&!window.confirm(question)))return false;
    wait(true);warn("");say("");gen.current++;
    try{
      const result=await request<{completed?:number;skipped?:number;nothing_to_print?:boolean}>(body);
      say(result.nothing_to_print?"已核实待打印 0 单，无需发送":result.completed===undefined?notice:`已完成 ${result.completed} 条，跳过 ${result.skipped} 条（状态变化或仍在发送）`);
      return true
    }
    catch(e){warn((e as Error).message);return false}
    finally{wait(false)}
  };
  const online=data?.device.online_status==="online";
  const monitor=data?.assurance;
  const props=data&&{data,busy,save};
  return <section className="ops31">
    <header className="o-head"><div>
      {data&&<div className="o-meta"><span className={"o-dot "+(online?"":"down")}/>B 工位{online?"在线":"离线"}
      <span>今日通知 <b>{data.today.total}</b></span><span>已送达 <b>{data.today.sent}</b></span>
      <span>更新于 {stamp(data.now).split(" ").pop()}</span></div>}</div>
      <div className="o-actions">
        <select aria-label="更多管理" disabled={busy} value={tab===7?5:tab>=1&&tab<=4?tab:0} onChange={e=>go(+e.target.value===5?7:+e.target.value)}>
          <option value={0}>更多管理</option>{tools.map((name,i)=><option key={name} value={i+1}>{name}{i===3&&data?.center.openCount?" ("+data.center.openCount+")":""}</option>)}
        </select>
        {data&&<button disabled={busy} onClick={()=>save({op:"pause",value:!data.paused},data.paused?"队列已恢复":"队列已暂停",data.paused?"恢复后将发送有效期内的待发通知，继续吗？":"暂停发送和值班？已提交的消息可能仍会送达。")}>
          {data.paused?<Play size={15}/>:<Pause size={15}/>}{data.paused?"恢复队列":"暂停队列"}</button>}
        <button aria-label="刷新通知记录" disabled={busy} onClick={refresh}><RefreshCw size={15}/>刷新</button>
      </div>
    </header>
    {monitor?.layoutProblem?<div className="o-alert" role="status"><strong>{monitor.layoutProblem.title}</strong>　{monitor.layoutProblem.reason}{monitor.layoutProblem.action}</div>:monitor?.alert&&<div className="o-alert" role="status">{monitor.alert}　从 {short(monitor.since)} 起，请检查{monitor.alert==="设备离线"?" B 的电源、网络和北极星程序。离线期间企微无法发送提醒。":"工位与异常记录。已提交的通知不会重发。"}</div>}
    {data?.paused&&<div className="o-alert">队列已暂停，恢复后才会继续核实群名和处理通知。</div>}
    {fetchError&&<div className="o-alert">{fetchError}</div>}
    {error&&<div role="alert" className="o-alert">{error}<button onClick={()=>warn("")}>知道了</button></div>}
    {info&&<div role="status" className="o-info"><Check size={16}/>{info}</div>}
    {!props&&!error&&!fetchError&&<p>正在加载通知…</p>}
    {props&&<div key={tab}>
      {tab===0&&<Records {...props} go={go}/>}
      {tab===6&&<Devices data={props.data}/>}
      {tab===7&&<><Reconciliation data={props.data}/>{props.data.week34&&<Week data={props.data} week={props.data.week34}/>}</>}
      {tab===1&&<Suppliers {...props} key={vendor} initialVendor={vendor}/>}
      {tab===2&&<Internal {...props}/>}
      {tab===3&&<Duty {...props}/>}
      {tab===4&&<Cases {...props} go={go}/>}
      {tab===10&&props.data.qianniuPrintReminder&&<PrintPanel {...props} state={props.data.qianniuPrintReminder} key={props.data.qianniuPrintReminder.config.revision}/>}
      {(tab===5||tab===9)&&<WorkReminder bag={tab===9} {...props} refresh={refresh}/>}
    </div>}
    {tab===6&&management(data?.device)}
  </section>
}
function useResend({data,busy,save}:PanelProps,warn:(message:string)=>void,done?:()=>void){
  const [previewing,preview]=useState(false);
  async function resend(x:Fault){
    if(busy||previewing)return;
    preview(true);warn("");
    try{
      const key={id:x.id,revision:x.revision,history:x.history};
      type Card=Part&{receipt:{vendor:string;title:string;color:string;warehouse:string};items:[string,number,string][]};
      const {parts:[job],token}=await request<{parts:Card[];token:string}>({op:"casePreview",...key});
      if(job.work_reminder){
        const question=["确认重新发送工作提醒？","目标群："+job.work_reminder.group,"",job.text].join("\n");
        if(await save({op:"caseRetry",...key,token},"已重新入队，请在通知记录查看发送结果",question))done?.();
        return;
      }
      const receipt=job.receipt,[,qty,unit]=job.items[0];
      const question=[
        job.supplier?"确认重新发送给厂家？":"确认重新发送到测试群？",
        "目标群："+(job.supplier?.group||roomName(data,job.room)),
        "厂家："+receipt.vendor,"商品："+receipt.title,"颜色："+receipt.color,
        "数量："+qty+unit,"仓库："+receipt.warehouse,"","发送内容",job.text
      ].join("\n");
      if(await save({op:"caseRetry",...key,token},"已重新入队，请在通知记录查看发送结果",question))done?.();
    }catch(e){warn((e as Error).message)}
    finally{preview(false)}
  }
  return {previewing,resend};
}

function Devices({data}:{data:Data}){
  const d=data.device, online=d.online_status==="online";
  const rules=d.active_rules||[],layout=d.polling?d.health33?.layout:undefined;
  return <div className="o-stack">
    <article>
      <div className="o-bar"><div className="o-actions"><Monitor size={20}/><h3>B 工位</h3><span className={"o-tag "+(online?"on":"danger")}>{online?"在线":"离线"}</span></div>
        <small>{d.polling?data.assurance?.layoutProblem?.title||deskStates[d.desk||"unknown"]:"通知程序未连接"}</small></div>
      {layout&&<p>{layout.mask>=0&&<>布局 mask={layout.mask}　</>}输入框自愈失败 {layout.failures}/3 次　{layout.reason==="tripped"?"已熔断，等待人工恢复":data.assurance?.layoutProblem?.action}</p>}
      <div className="n-grid">{[["客户端版本",d.client_version?"v"+d.client_version:"未上报"],["最新发布版本",d.latest_release_version?"v"+d.latest_release_version:"暂无发布信息"],["最近心跳",when25(d.last_seen_at)]].map(([k,v])=><div key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
    </article>
    <div className="n-rules">{Array.from(new Set(rules.map(r=>r.section))).map(section=><article key={section}><h3>{section}</h3>
      {rules.filter(r=>r.section===section).map((r,i)=><div className="o-row" key={i}><div><b>{r.name}</b><p>{r.value}</p></div><span className={"o-tag "+(r.state==="已开启"?"on":r.state==="已关闭"?"":"warn")}>{r.state}</span></div>)}
    </article>)}</div>
    {!!d.incidents?.length&&<article><h3>最近工位告警</h3>{d.incidents.map(({at,room,problem},i)=><div key={i} className="o-row"><div><b>{roomName(data,room)} · {problem.title}</b><p>{problem.reason} {problem.action}</p></div><small>{problem.code} · {short(at)}</small></div>)}</article>}
    {!rules.length&&<article>等待服务端上报规则</article>}
  </div>
}

function Records({data,busy,save,go}:PanelProps&{go:(tab:number)=>void}){
  const [text,find]=useState(""),[filter,pick]=useState("全部"),[selected,select]=useState<string[]>([]),[err,warn]=useState("");
  const {previewing,resend}=useResend({data,busy,save},warn);
  const [elapsed,setElapsed]=useState(0);
  useEffect(()=>{
    setElapsed(0);
    const hasCountdown=data.jobs.some(j=>j.editorSince&&!j.editorClosed&&j.state==="queued"&&j.editorDue&&j.editorDue>data.now);
    if(!hasCountdown)return;
    const t=window.setInterval(()=>setElapsed(s=>s+1),1000);
    return ()=>clearInterval(t);
  },[data.now,data.jobs]);
  const liveNow=data.now+elapsed;
  const status=(j:Job)=>j.resubmitted?"已完成":["review","lookup_failed","expired","unsent"].includes(j.state)?"异常":
    ["queued","reserved","submitted"].includes(j.state)?"待发送":j.state==="cancelled"&&!["已人工结单","已人工发送"].includes(j.reason)?"已取消":"已完成";
  const matches=data.jobs.filter(j=>[target(data,j),j.data.ref,j.data.kind,j.data.text,data.vendors[j.data.vendor],j.ord,j.problem?.title,j.reason].join(" ").toLowerCase().includes(text.trim().toLowerCase()));
  const rows=matches.filter(j=>filter==="全部"||filter===status(j));
  const ids=rows.filter(j=>status(j)==="异常").map(j=>j.id);
  const chosen=ids.filter(id=>selected.includes(id));
  const other=data.center.cases.filter(x=>x.state==="待处理"&&!data.jobs.some(j=>j.id===x.jobId));
  const faultText=(j:Job)=>(j.editorKind&&editorFaults[j.editorKind])||j.reason||"等待复查";
  async function complete(job_ids:string[]){
    if(await save({op:"batchComplete",job_ids},"已结单",`确认将 ${job_ids.length} 条异常标为完成？请先核对群内记录。此操作只结单，不发送消息，也不计入送达。`)) select([]);
  }
  return <div className="o-stack">
    <div className="n-toolbar"><div className="o-actions">{["全部","待发送","异常","已完成"].map(k=><button key={k} aria-pressed={filter===k} onClick={()=>{pick(k);select([])}}>{k}{["待发送","异常"].includes(k)&&" ("+matches.filter(j=>status(j)===k).length+")"}</button>)}</div>
      <label className="o-search"><Search size={16}/><input placeholder="搜索群名、编号或消息内容" value={text} onChange={e=>{find(e.target.value);select([])}}/></label></div>
    {other.length>0&&<div><button className="o-link" onClick={()=>go(4)}>查看其他待处理异常（{other.length}）</button></div>}
    {(ids.length>0||filter==="异常")&&<div className="n-batch">
      <label className="o-check"><input type="checkbox" disabled={busy||!ids.length} checked={!!ids.length&&ids.length===chosen.length} onChange={e=>select(e.target.checked?ids:[])}/>全选当前异常</label>
      <button className="primary" disabled={busy||!chosen.length} onClick={()=>complete(chosen)}>批量标为已完成（已选 {chosen.length} 条）</button>
    </div>}
    {err&&<div role="alert" className="o-alert">{err}<button onClick={()=>warn("")}>知道了</button></div>}
    {!rows.length&&<article className="o-empty">暂无匹配通知</article>}
    {rows.map(j=>{
      const activeRetry=!!(j.editorSince&&!j.editorClosed);
      const attempt=Math.max(1,j.editorAttempt||1);
      const leftSec=activeRetry&&j.state==="queued"&&j.editorDue?Math.max(0,j.editorDue-liveNow):0;
      const state=status(j), failed=state==="异常";
      const x=data.center.cases.find(x=>x.jobId===j.id&&(x.retry||x.history));
      const issue=j.problem;
      return <article className="n-job" key={j.id}>
      <div className="n-line"><div className="o-actions">
        {failed&&<label className="o-check"><input type="checkbox" aria-label={"选择异常 "+j.data.ref} checked={chosen.includes(j.id)} disabled={busy} onChange={e=>select(e.target.checked?[...chosen,j.id]:chosen.filter(id=>id!==j.id))}/></label>}
        <b>{target(data,j)}</b><span className="o-tag">{j.data.work_reminder?.qianniu_print?"千牛清单":j.data.work_reminder?.bag_silkscreen?"提袋丝印工单":j.data.work_reminder?"UV 工单":j.data.qianniu?"千牛":j.data.kind}</span><small>{short(j.created)}</small></div>
        <span className={"o-tag "+(failed?"danger":state==="已完成"?"on":state==="待发送"?"warn":"")}>{j.resubmitted?"已重新提交":state==="待发送"&&j.state!=="queued"?label(j.state):state}</span></div>
      <p className="n-copy">{j.data.text.replace(/\n/g,"　")}</p>
      {failed&&<div className="n-problem"><TriangleAlert size={16}/><div><b>{issue?.title||faultText(j)}</b><div>{issue?.reason||"无法确认发送结果。"} {issue?.action||"请先核对原群记录。"}</div></div><small>{issue?.code||j.editorKind||j.reason}<br/>{short(j.updated)}</small></div>}
      <div className="n-foot">
      <div className="n-controls">
      {x&&<button type="button" className="primary" disabled={busy||previewing} onClick={()=>resend(x)}>重新发送</button>}
      {failed&&<button type="button" disabled={busy} onClick={()=>complete([j.id])}>标为完成</button>}
      {failed&&!x&&<small>{j.state==="review"?"请在详情中核实发送结果":"请核实原单后人工处理"}</small>}
      </div>
      <details className="n-details"><summary>查看详情 <ChevronDown size={14}/></summary>
      <section className="o-detail"><div><p>通知编号 {j.data.ref}　{data.vendors[j.data.vendor]}　{j.reason}</p><pre>{j.data.text}</pre></div>
      <div className="o-actions">
        {activeRetry ? <>
          <span>
            原因：{faultText(j)} · 第 {attempt} 次复查
            {j.state==="queued"&&j.editorDue?(leftSec>0?` · 剩余 ${leftSec} 秒`:" · 即将复查"):""}
          </span>
          <button type="button" disabled={busy} onClick={()=>save({op:"editorHandled",id:j.id,tag:j.tag,since:j.editorSince},
            "已停止告警","仅停止本次手机告警，排队任务仍会复查。已补发请选「已人工发送」。")}>已处理</button>
        </>:null}
        {!!j.data.vendor && ["queued","review","reserved","submitted"].includes(j.state) ?
          <button type="button" disabled={busy} onClick={()=>{
            const freeze=["reserved","submitted"].includes(j.state);
            save({op:"manualSent",id:j.id,room:j.data.room,rev:j.rev,tag:j.tag,state:j.state},
              freeze?"已冻结，请核对在途点击与草稿":"已核销全部明细",
              freeze?"可能正在发送。先冻结并核对，切勿重复补发。":"确认已人工发送「"+j.data.ref+"」全部明细？请逐项核对厂家群、数量和正文。")
          }}>{["reserved","submitted"].includes(j.state)?"冻结核对":"已人工发送"}</button>:null}
        {(j.state==="queued"?["cancel"]:j.state==="review"?["verified","unsent"]:[]).map(op=>{
        const name=op==="cancel"?"取消发送":op==="verified"?"确认已发送":"确认未发送";
        return <button type="button" key={op} disabled={busy} onClick={()=>save({op,id:j.id},"通知状态已更新",name+"「"+j.data.ref+"」？请先核对群内实际消息。")}>{name}</button>})}</div>
      </section></details></div></article>})}
    <small>最近 100 条通知</small>
  </div>
}
function Reconciliation({data}:{data:Data}){
  const a=data.assurance,h=data.device.health33;
  const [yesterday,choose]=useState(false);
  if(!a)return null;
  const r=a.reports.find(x=>yesterday?x.day!==a.today:x.day===a.today);
  return <article className="o-reconcile">
    <div className="o-bar"><h3>进货对账 <small>{r?short(r.at)+" 核对":""}</small></h3>
      <div className="o-actions">{["今天","昨天"].map((t,i)=><button key={t} aria-pressed={yesterday===!!i} className={yesterday===!!i?"primary":""} onClick={()=>choose(!!i)}>{t}</button>)}</div></div>
    {r?<div className="o-balances">{[["应通知明细",r.total],["已送达",r.sent],["待发送",r.waiting],["未送达或待核对",r.failed],["疑似漏发",r.missing],["数据差异",r.mismatch],["疑似重复",r.duplicate]].map(([k,v],i)=>
      <span className={i>2&&v?"o-red":""} key={k}>{k} <b>{v}</b></span>)}</div>:<p>{yesterday?"暂无昨日对账":"等待首次 ERP 核对"}</p>}
    <small>{r&&r.day+"　"+r.notices+" 条进货通知，"+r.excluded+" 行不在自动通知范围。"}约每 3 分钟按 ERP 入库明细核对，合并通知按明细逐行计数。差异请到异常处理查看。</small>
    <details><summary>工位与扫描详情　{a.retry>0?a.retry+" 条等待重新定位":""}</summary>
      <div className="o-balances"><span>B 心跳　{when25(data.device.at)}</span><span>进货扫描　{when25(data.parallel.pulse.at)} {data.parallel.pulse.ok?"正常":"待检查"}</span>
      <span>对账　{a.auditOK?"正常":"等待核对"}</span>
      {h?.v&&<><span>连续运行 {Math.floor((h.uptime||0)/60)} 分钟</span><span>待上传回执 {h.pending}</span><span>执行器重启 {h.restarts} 次</span></>}</div>
      <small>仅在尚未输入时重新搜索进货群。发送结果不明时暂停该条，等待人工核实。</small>
    </details>
  </article>
}

function Internal({data,busy,save}:PanelProps){
  const r=data.center.rules;
  const [f,set]=useState({...r,group:data.center.group,daily:data.assurance?.daily??true});
  useEffect(()=>set({...r,group:data.center.group,daily:data.assurance?.daily??true}),[r.revision,data.center.group,data.assurance?.daily]);
  const options=Array.from(new Set(["北极星通知中心",data.center.group,...data.discovery.groups.filter(x=>x.mode==="客户群").map(x=>x.name)]));
  const a="厂家：示例厂家，送至百鑫",b="商品：刻度半斤红色3件";
  return <article><h3>内部通知</h3><div className="o-pair"><div className="o-stack">
    <label>接收群<select value={f.group} onChange={e=>set({...f,group:e.target.value})}>{options.map(n=><option key={n}>{n}</option>)}</select></label>
    <small>仅选择已核实的内部工作群。该群也将接收值班提醒，不参与下班回复。</small>
    {(["sent","posted","issue"] as const).map((k,i)=><label className="o-check" key={k}><input type="checkbox" checked={f[k]} onChange={e=>set({...f,[k]:e.target.checked})}/>{["进货通知已发送","新进货已入库","异常与待核对提醒"][i]}</label>)}
    <label className="o-check"><input type="checkbox" checked={f.daily} onChange={e=>set({...f,daily:e.target.checked})}/>每天 09:00 汇总前一天的进货对账</label>
    <small>按北京时间统计，日报只发到内部群。{data.assurance?.last?.state?"最近一次　"+when25(data.assurance.last.updated)+"　"+label(data.assurance.last.state):""}</small>
    <label>通知模板<select value={f.style} onChange={e=>set({...f,style:e.target.value})}><option>厂家优先</option><option>商品优先</option></select></label>
    <button disabled={busy} className="primary" onClick={()=>save({op:"center23",...f},"已保存内部通知",f.group===data.center.group?undefined:"请确认「"+f.group+"」是内部工作群。保存后该群会收到厂家、商品和客户跟进信息，原内部群将停止接收。")}>保存内部通知</button>
  </div><div><h4>消息预览</h4><pre>{["进货通知已发送",...(f.style==="厂家优先"?[a,b]:[b,a]),"编号2207原单2206 16:25"].join("\n")}</pre>
    <small>同一批进货全部确认送达后，汇总提醒一次。</small>
    {data.center.errors.slice(0,3).map(e=><p key={e.ref+e.created}>{e.ref}　{e.reason}</p>)}</div></div></article>
}

function Duty({data,busy,save}:PanelProps){
  const d=data.duty,c=d.config;
  const [form,set]=useState(c),[skip,dates]=useState(c.skip.join("，")),[txt,search]=useState("");
  useEffect(()=>{set(c);dates(c.skip.join("，"))},[c.revision]);
  const t=d.templates[form.style],groups=data.discovery.groups.filter(x=>x.name.includes(txt.trim()));
  return <div className="o-stack"><article>
    <div className="o-bar"><h3>下班值班</h3><span className={"o-tag "+(d.active?"on":"")}>{!c.enabled?"已关闭":d.active?"值班中":"等待值班"}</span></div>
    <div className="o-pair"><div className="o-stack">
      <label className="o-check"><input type="checkbox" checked={form.enabled} onChange={e=>set({...form,enabled:e.target.checked})}/>开启每日下班值班</label>
      <div className="o-actions">{(["start","end"] as const).map((k,i)=><label key={k}>{i?"次日结束":"晚间开始"}<input type="time" value={form[k]} onChange={e=>set({...form,[k]:e.target.value})}/></label>)}</div>
      <label>停班日期<input placeholder="如 2027-01-01，多个日期用逗号隔开" value={skip} onChange={e=>dates(e.target.value)}/></label>
      <label>回复话术<select value={form.style} onChange={e=>set({...form,style:e.target.value})}><option value="standard">标准</option><option value="short">简短</option></select></label>
      <button className="primary" disabled={busy} onClick={()=>save({op:"dutySave",revision:form.revision,enabled:form.enabled,start:form.start,end:form.end,rooms:form.rooms,style:form.style,skip:skip.trim()?skip.trim().split(/[，,\s]+/):[]},"值班设置已保存")}>保存值班设置</button>
    </div><div><h4>回复预览</h4><pre>{["晚上　"+t.night,"凌晨　"+t.dawn,"早上　"+t.morning].join("\n\n")}</pre>
    <small>确认新消息后等待 {d.wait} 秒。无人接手时先通知内部群，核实后再回复原群，每群每晚最多一次。</small></div></div>
    </article>
    {data.learning35&&<StaffList saved={data.learning35} busy={busy} save={save}/>}
    {data.channel38&&<Channel38Panel data={data} ch={data.channel38} busy={busy} save={save}/>}
    {data.learning35&&<Learning data={data} saved={data.learning35} busy={busy} save={save}/>}
    <article><div className="o-bar"><h3>群聊监控 <small>上次扫描 {when25(data.discovery.scan.at)}</small></h3><label className="o-search"><Search size={16}/><input placeholder="查找群聊" value={txt} onChange={e=>search(e.target.value)}/></label></div>
    <Navigation351 data={data}/>
    {groups.map(x=><div key={x.room} className="o-row"><div><b>{x.name}</b><small>{x.mode}　{x.duty||x.room<4&&c.rooms.includes(x.room)?"按时段值班":"不回复"}　{x.unread?"有未读":""}　{d.rows[x.room]?.state||x.status}</small></div>
    </div>)}
    {!groups.length&&<p>没有匹配的群聊</p>}</article></div>
}
function Navigation351({data}:{data:Data}){
  const scan=data.discovery.scan,nav=scan.nav;
  if(!nav)return null;
  const reasons:Record<string,string>={structure:"搜索结果格式不清",query:"搜索词未识别",name_count:"群名或人数未读全",no_match:"未找到完整群名",no_section:"未找到群聊分类",title:"进入后群名不符",members:"未确认群成员",changed:"画面或焦点变化"};
  return <div className="o-help">
    <p>列表未读 {scan.dots||0}　未确认名称 {nav.unknown}　本次运行已直接打开 {nav.direct} 次</p>
    {nav.paused>0&&<><p>连续 3 次未核实，{nav.paused} 个会话暂缓查找 30 分钟。进货通知照常处理。</p>
      {nav.detail.map(([id,kind,why,left],i)=><p key={i}>
        {id?roomName(data,id):kind==="binding"?"待绑定进货群":"未确认会话"} · {reasons[why]} · {when25((scan.at||0)+left)} 后可重试
      </p>)}</>}
  </div>
}
const lines35=(s:string)=>s.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
function StaffList({saved,busy,save}:{saved:Learning35;busy:boolean;save:Save}){
  // The single global list of internal staff and admins, shared by daytime
  // observation and night duty. Edits are add/remove so two admins never
  // overwrite each other's full list.
  const [adding,write]=useState(""),[query,find]=useState(""),[open,toggle]=useState(false);
  const shown=saved.staff.filter(n=>n.toLowerCase().includes(query.trim().toLowerCase()));
  const add=lines35(adding);
  return <article className="o-staff35">
    <div className="o-bar"><h3>内部人员名单 <small>全局 {saved.staff.length} 人 · 白天观察与下班值班共用</small></h3>
      <button aria-expanded={open} onClick={()=>toggle(!open)}>{open?"收起名单":"查看与管理"}</button></div>
    <p>名单内昵称的发言视为员工接手，不触发下班回复；未列入的左侧昵称按客户处理。所有客户群共用这一份名单，无需逐群设置。</p>
    {open&&<div className="o-stack">
      <label>新增昵称（每行一个，可一次粘贴多人）<textarea rows={3} value={adding} onChange={e=>write(e.target.value)}/></label>
      <div className="o-actions"><button className="primary" disabled={busy||!add.length}
        onClick={async()=>{if(await save({op:"staff35",revision:saved.revision,add},"已新增 "+add.length+" 个昵称"))write("")}}>加入名单</button>
        <label className="o-search"><Search size={16}/><input placeholder="查找昵称" value={query} onChange={e=>find(e.target.value)}/></label></div>
      <small>按完整昵称识别，每个最长 60 字，重复昵称自动合并。保存后 B 会重新核对待处理的值班消息。</small>
      {!saved.staff.length&&<div className="o-empty">名单为空</div>}
      <ul className="o-names35">{shown.map(n=><li key={n}><span>{n}</span>
        <button aria-label={"删除 "+n} title="删除" disabled={busy}
          onClick={()=>save({op:"staff35",revision:saved.revision,remove:[n]},"已删除「"+n+"」","从全局名单删除「"+n+"」？删除后其发言按客户处理。")}>×</button></li>)}</ul>
      {!!query.trim()&&!shown.length&&<p>没有匹配的昵称</p>}
    </div>}
  </article>
}
const CHANNEL_STATUS: Record<string, string> = {
  pending_call: "等待调用大脑",
  calling: "调用北极星中",
  pending_enqueue: "待入发送队列",
  queued: "已入队待发",
  reserved: "核对输入中",
  submitted: "已提交待回读",
  confirmed: "已原路回发",
  verified: "人工确认已发",
  gateway_failed: "网关降级未发",
  failed: "入队失败",
  cancelled: "已取消",
  expired: "已过期",
};
function Channel38Panel({data,ch,busy,save}:{data:Data;ch:Channel38State;busy:boolean;save:Save}){
  const cfg=ch.config;
  const [enabled,setEnabled]=useState(cfg.enabled);
  const [rooms,setRooms]=useState<number[]>(cfg.rooms);
  const [botsText,setBotsText]=useState(cfg.bot_names.join("，"));
  const [openRuns,setOpenRuns]=useState(false);
  useEffect(()=>{
    setEnabled(cfg.enabled);
    setRooms(cfg.rooms);
    setBotsText(cfg.bot_names.join("，"));
  },[cfg.revision]);
  const testRooms=data.rooms.filter(r=>r.room>=1&&r.room<=3&&r.enabled&&r.role!=="只读");
  const customerRooms=data.discovery.groups.filter(g=>g.room>4&&g.mode==="客户群"&&g.duty);
  const toggleRoom=(room:number)=>setRooms(prev=>prev.includes(room)?prev.filter(x=>x!==room):[...prev,room].sort((a,b)=>a-b));
  const onSave=()=>{
    const bots=botsText.split(/[，,\s]+/).map(x=>x.trim()).filter(Boolean);
    void save({op:"channelSave",revision:cfg.revision,enabled,rooms,bot_names:bots.length?bots:["北极星","北极星AI"]},"北极星问答通道设置已保存");
  };
  return <article>
    <div className="o-bar">
      <h3>管理员 @ 北极星问答 <small>统一通道网关 · 仅全局内部人员名单可触发</small></h3>
      <span className={"o-tag "+(cfg.enabled&&ch.env.ready&&data.device.channel38?"on":"warn")}>
        {!cfg.enabled?"已关闭":!ch.env.tokenConfigured?"缺少网关密钥":!data.device.channel38?"等待 B 端升级":"已就绪 · "+ch.activeRooms.length+" 个群"}
      </span>
    </div>
    <p>仅在下方勾选的群聊中，当「内部人员名单」内的管理员明确 @ 机器人时，由服务端固定以 external_admin 策略调用北极星大脑并原路回发。非管理员与未勾选群严格拦截，绝不影响进货通知与 UV 工单提醒。</p>
    <div className="o-pair">
      <div className="o-stack">
        <label className="o-check">
          <input type="checkbox" checked={enabled} onChange={e=>setEnabled(e.target.checked)}/>
          开启管理员 @ 北极星统一通道问答
        </label>
        <label>
          触发 @ 昵称（默认「北极星，北极星AI」，多个用逗号隔开）
          <input value={botsText} onChange={e=>setBotsText(e.target.value)} placeholder="北极星，北极星AI"/>
        </label>
        <small>
          鉴权复用现有只读密钥（{ch.env.tokenConfigured?"已配置":"未配置"}）· B 端能力位：{data.device.channel38?"已上报 channel38":"未上报"}
        </small>
      </div>
      <div className="o-stack">
        <h4>允许触发的群范围（默认仅「北极星测试群」）</h4>
        <div className="o-actions">
          {testRooms.map(r=>(
            <label className="o-check" key={r.room}>
              <input type="checkbox" checked={rooms.includes(r.room)} onChange={()=>toggleRoom(r.room)}/>
              {r.name}
            </label>
          ))}
        </div>
        {!!customerRooms.length&&<>
          <small>已核实的客户群（可选放开，仅管理员 @ 生效，客户发言保持原值班规则）：</small>
          <div className="o-actions">
            {customerRooms.map(g=>(
              <label className="o-check" key={g.room}>
                <input type="checkbox" checked={rooms.includes(g.room)} onChange={()=>toggleRoom(g.room)}/>
                {g.name}
              </label>
            ))}
          </div>
        </>}
        <div className="o-actions">
          <button className="primary" disabled={busy} onClick={onSave}>保存通道设置</button>
          <button onClick={()=>setOpenRuns(!openRuns)}>{openRuns?"收起调用记录":"查看最近记录 ("+ch.runs.length+")"}</button>
        </div>
      </div>
    </div>
    {openRuns&&<div className="o-stack">
      {!ch.runs.length&&<div className="o-empty">暂无通道调用记录</div>}
      {ch.runs.map(r=>(
        <details key={r.id}>
          <summary className="o-run37">
            <small>{short(r.createdAt)}</small>
            <span>{r.group}</span>
            <b>{r.sender}</b>
            <span className="o-clip">{r.content}</span>
            <span className={"o-tag "+(r.status==="gateway_failed"||r.status==="failed"?"warn":r.status==="confirmed"||r.status==="verified"?"on":"")}>
              {r.denied?"策略拒绝 · ":""}{CHANNEL_STATUS[r.status]||r.status}
            </span>
            <ChevronDown size={15}/>
          </summary>
          <section className="o-detail"><div>
            <p>耗时 {r.elapsedMs}ms{r.reason?" · "+r.reason:""}{r.jobId?" · 任务 "+r.jobId.slice(0,10):""}</p>
            {r.error&&<p className="o-red">说明：{r.error}</p>}
            {r.replyText&&<pre>{r.replyText}</pre>}
          </div></section>
        </details>
      ))}
    </div>}
  </article>
}
function Cases({data,busy,save,go}:PanelProps&{go:(t:number,id?:number)=>void}){
  const [page,set]=useState<{rows:Fault[],offset:number}>(),[all,toggle]=useState(false),[err,warn]=useState("");
  const offset=page?.offset||0,items=page?.rows||data.center.cases;
  const rows=items.filter(x=>all||x.state==="待处理");
  const [selected,select]=useState<string[]>([]);
  const pending=rows.filter(x=>x.state==="待处理");
  const chosen=pending.filter(x=>selected.includes(x.id));
  const {previewing,resend}=useResend({data,busy,save},warn,()=>set(undefined));
  async function closeCases(){
    const job_ids=chosen.flatMap(x=>x.jobId?[x.jobId]:[]);
    const case_ids=chosen.filter(x=>!x.jobId).map(x=>x.id);
    if(await save({op:"batchComplete",job_ids,case_ids},"已结单",`确认完成 ${chosen.length} 条异常？请先核对原群。此操作不会发送消息或计入送达。`)){
      set(undefined);select([]);
    }
  }
  async function load(offset:number){
    select([]);
    if(!offset){set(undefined);return}
    try{warn("");const list=await request<{rows:Fault[]}>({op:"caseList",offset});set({...list,offset})}catch(e){warn((e as Error).message)}
  }
  return <article><div className="o-bar"><h3>异常处理 <small>待处理 {data.center.openCount}</small></h3>
    <button onClick={()=>{toggle(!all);set(undefined)}}>{all?"只看待处理":"查看全部异常"}</button></div>
    {err&&<p role="alert">{err}</p>}
    {!!pending.length&&<div className="n-batch"><label className="o-check"><input type="checkbox" checked={chosen.length===pending.length} onChange={e=>select(e.target.checked?pending.map(x=>x.id):[])}/>全选当前异常</label>
      <button className="primary" disabled={busy||!chosen.length} onClick={closeCases}>批量标为已完成（已选 {chosen.length} 条）</button></div>}
    {rows.map(x=><div className="o-row" key={x.id}><div>
      {x.state==="待处理"&&<label className="o-check"><input aria-label={"选择 "+x.id} type="checkbox" checked={selected.includes(x.id)} onChange={e=>select(e.target.checked?[...selected,x.id]:selected.filter(id=>id!==x.id))}/></label>}
      <b>{x.reason}　{x.ref}</b>
      {x.problem&&<p>{x.problem.reason} {x.problem.action}</p>}<p>{[data.vendors[x.vendor],x.title,x.color,x.qty,x.warehouse].filter(Boolean).join("　")}</p>
      <small>{short(x.created)}　{x.state}　{x.delivery?"内部提醒 · "+label(x.delivery):""}</small></div>
      {x.history&&<button disabled={busy||previewing} onClick={()=>resend(x)}>重新发送</button>}
      {x.state==="待处理"&&<div className="o-actions">{x.jobState==="review"?<>
       <button onClick={()=>go(0)}>核对原通知</button>
       {x.retry&&<button className="primary" disabled={busy||previewing} onClick={()=>resend(x)}>重新发送</button>}
      </>:<>
       {x.retry&&<button className="primary" disabled={busy||previewing} onClick={()=>resend(x)}>重新发送</button>}
       {x.vendor>0&&!!data.vendors[x.vendor]&&<button onClick={()=>go(1,x.vendor)}>查看绑定</button>}
       {["已处理","已忽略"].map(s=><button key={s} disabled={busy} onClick={async()=>{if(await save({op:"caseAction",id:x.id,revision:x.revision,state:s},"异常已更新","标记为"+s+"？不会重新发送消息。"))set(undefined)}}>{s==="已处理"?"标记已处理":"忽略本次"}</button>)}</>}</div>}
    </div>)}
    {!rows.length&&<div className="o-empty">暂无{all?"":"待处理"}异常</div>}
    {(offset>0||items.length===100)&&<div className="o-actions"><button disabled={!offset} onClick={()=>load(offset-100)}>上一页</button><button disabled={items.length<100} onClick={()=>load(offset+100)}>下一页</button></div>}
  </article>
}

type Bucket={total:number;sent:number;waiting:number;review:number;failed:number;formal:number;rate:number|null};
type Week34={summary:Bucket;days:(Bucket&{day:string})[];vendors:(Bucket&{vendor:number})[];
  faults:{reason:string;total:number;pending:number}[]};
type Learning35={enabled:boolean;active:boolean;revision:number;staff:string[];
  groups:{room:number;customers:number;staffCount:number;pairs:number;uncertain:number;recent:number}[]};
type Text35={seq:number;at:number;kind:string;sender:string;body:string;state:string;question?:string;asker?:string;asked?:number};
const rate34=(x:Bucket)=>x.rate==null?"—":x.rate+"%";

function History35({keyId,mode,data}:{keyId:number;mode:"learn"|"delivery";data:Data}){
  type Result={rows:(Text35|Job&{seq:number})[];next:number};
  const [pages,stack]=useState([0]),[result,set]=useState<Result>(),[err,warn]=useState("");
  const learn=mode==="learn",pos=pages[pages.length-1];
  useEffect(()=>{
    let open=true;
    set(undefined);warn("");
    request<Result>(learn?{op:"learnPage35",room:keyId,before:pos}:{op:"deliveries34",vendor:keyId,before:pos})
      .then(v=>{if(open)set(v)}).catch(e=>{if(open)warn(e.message)});
    return ()=>{open=false};
  },[keyId,learn,pages,pos]);
  return <section className="o-history35">
    <div className="o-bar"><b>{learn?roomName(data,keyId):data.vendors[keyId]||"厂家 "+keyId} · 最近 7 天</b>
      <div className="o-actions"><button onClick={()=>stack([0])}>刷新记录</button>
        {pages.length>1&&<button onClick={()=>stack(pages.slice(0,-1))}>上一页</button>}
        {!!result?.next&&<button onClick={()=>stack([...pages,result.next])}>下一页</button>}</div></div>
    {err?<p role="alert">{err}</p>:!result?<p>正在读取…</p>:!result.rows.length?<p>暂无记录</p>:null}
    {result?.rows.map(row=><div className="o-event35" key={row.seq}>
      {"kind" in row?<><small>{short(row.at)}　{row.kind}　{row.sender}　{row.state}</small>
        {row.question&&<blockquote>{row.asker}　{when25(row.asked)}<br/>{row.question}</blockquote>}
        {row.body&&<p>{row.body}</p>}</>:<><small>{short(row.created)}　{target(data,row)}　{label(row.state)}　编号 {row.data.ref}</small>
          <p>{row.data.text}</p>{row.reason&&<small>{row.reason}</small>}</>}
    </div>)}
  </section>
}

function Week({data,week}:{data:Data;week:Week34}){
  const [open,toggle]=useState(false),[vendor,choose]=useState(0);
  const t=week.summary;
  const stats=(v:Bucket)=><><span>{v.sent} / {v.total}</span><span>{v.waiting} 待发</span><span>{v.review} 待核对</span>
    <span>{v.failed} 未送达</span><b>{rate34(v)}</b></>;
  return <article className="o-reconcile">
    <div className="o-bar"><h3>近 7 天进货 <small>自动通知 · 按条统计</small></h3>
      <button aria-expanded={open} onClick={()=>{toggle(!open);choose(0)}}>{open?"收起统计":"查看趋势与厂家记录"}</button></div>
    <div className="o-balances"><span>送达率 <b>{rate34(t)}</b></span><span>送达 / 总计 <b>{t.sent} / {t.total}</b></span>
      <span>正式群 <b>{t.formal}</b></span><span>测试群 <b>{t.total-t.formal}</b></span>
      <span>待发送 <b>{t.waiting}</b></span><span className={t.review+t.failed?"o-red":""}>待核对或未送达 <b>{t.review+t.failed}</b></span></div>
    {open&&<><small>按北京时间统计含今天的 7 个自然日。送达率为已回读或人工确认送达的条数除以总条数减去待发送条数后的结果。合并通知计一条，不含手动回放。</small>
      <h4>按天查看</h4>{week.days.map(v=><div key={v.day} className="o-metrics34"><b>{v.day.slice(5)}</b>{stats(v)}</div>)}
      <h4>厂家发送记录</h4>{!week.vendors.length&&<p>暂无自动进货通知</p>}
      {week.vendors.map(v=><div key={v.vendor}><div className="o-metrics34">
        <button aria-expanded={vendor===v.vendor} onClick={()=>choose(vendor===v.vendor?0:v.vendor)}>{data.vendors[v.vendor]||"厂家 "+v.vendor}</button>{stats(v)}</div>
        {vendor===v.vendor&&<History35 mode="delivery" data={data} keyId={v.vendor}/>}</div>)}
      <h4>通知中心全部异常</h4>{!week.faults.length&&<p>暂无异常</p>}
      {week.faults.map(v=><div key={v.reason} className="o-row"><b>{v.reason}</b><span>{v.total} 次，待处理 {v.pending} 次</span></div>)}
    </>}
  </article>
}

function Learning({data,saved,busy,save}:PanelProps&{saved:Learning35}){
  const [chosen,choose]=useState(0),[edit,change]=useState(false),[on,toggle]=useState(saved.enabled);
  useEffect(()=>{toggle(saved.enabled)},[saved.revision,saved.enabled]);
  const c=data.duty.config,groups=data.discovery.groups.filter(g=>g.mode==="客户群");
  const stats=saved.groups;
  return <article className="o-learn35">
    <div className="o-bar"><h3>白天观察 <small>{c.end} – {c.start} · 仅记录</small></h3>
      <span className={"o-tag "+(saved.active?"on":"")}>{!saved.enabled?"已关闭":!saved.active?"时段外或已暂停":data.device.polling?"观察已开启":"等待 B 连接"}</span></div>
    <p>只记录已确认客户群的新文字。管理员可查看 7 天，时间为 B 观察时间。候选问答按发言顺序关联，需人工核实。不会自动回复或写入知识库。</p>
    <div className="o-bar"><small>员工识别使用上方内部人员名单（{saved.staff.length} 人）· 本机右侧发言按人工识别</small>
      <button onClick={()=>change(!edit)}>{edit?"收起设置":"观察设置"}</button></div>
    {edit&&<div className="o-stack">
      <label><input type="checkbox" checked={on} onChange={e=>toggle(e.target.checked)}/> 开启白天观察</label>
      <div><button className="primary" disabled={busy} onClick={()=>save({op:"learning35",revision:saved.revision,enabled:on},"白天观察设置已保存")}>保存观察设置</button></div>
    </div>}
    <h4>最近 7 天 · 客户群记录</h4>
    {!groups.length&&<p>尚未发现客户群</p>}
    {groups.map(g=>{const r=stats.find(x=>x.room===g.room);return <div key={g.room}>
      <div className="o-row"><div><b>{g.name}</b>
        <small>客户发言 {r?.customers||0}　员工发言 {r?.staffCount||0}　候选问答 {r?.pairs||0}　待核对 {r?.uncertain||0}　{when25(r?.recent)}</small></div>
        <button onClick={()=>choose(chosen===g.room?0:g.room)}>{chosen===g.room?"收起记录":"查看问答"}</button></div>
      {chosen===g.room&&<History35 keyId={g.room} data={data} mode="learn"/>}
    </div>})}
  </article>
}

const REMINDER_SLOT_META: { key: ReminderSlotKey; desc: string }[] = [
  { key: "evening", desc: "累计未完成总数与本轮完成数" },
  { key: "night", desc: "最早下单的前 15 条未完成明细" },
  { key: "morning", desc: "上一轮完成数与累计待制作清单" },
];
const REMINDER_SCOPES: { value: ReminderConfig["scope"]; label: string }[] = [
  { value: "all", label: "全部礼盒工单（默认）" },
  { value: "exclude_screen_print", label: "排除丝印单" },
  { value: "uv_only", label: "仅含 UV 工单" },
];
const REMINDER_STATUS: Record<string, string> = {
  claimed: "拉取中",
  erp_retrying: "ERP重试中",
  erp_failed: "ERP失败",
  skipped_zero: "0单静音跳过",
  pending_enqueue: "等待队列/B端",
  queued: "已入队待发",
  reserved: "核对输入",
  submitted: "提交待回读",
  confirmed: "B 已回读",
  verified: "人工确认已发",
  review: "需要核对",
  unsent: "确认未发",
  cancelled: "已取消",
  expired: "已过期",
  failed: "入队失败",
};
const REMINDER_TEST_ROOMS = ["北极星测试群", "北极星测试群2", "北极星测试群3"];

type PrintConfig = {
  enabled:boolean; target_group:string; time:string; stale_minutes:number;
  send_warnings:boolean; note:string; revision:number;
};
type PrintState = {
  config:PrintConfig; coverage?:string; hidden?:boolean; groups:string[]; warning:boolean; is_stale:boolean; preview_text:string;
  snapshot:null|{captured_at:number;received_at:number};
  runs:{id:string;status:string;error:string;created_at:number;is_test:number;target_group:string}[];
};

function PrintPanel({data,busy,save,state}:{state:PrintState}&PanelProps) {
  const {config,snapshot}=state;
  const [form,set]=useState(config);
  const dirty=JSON.stringify(form)!==JSON.stringify(config);
  const ready=data.device.qianniuPrintReminder && data.device.online_status==="online";
  return <div className="o-stack">
    <article>
      <div className="o-bar">
        <h2>今日待打印快递清单</h2>
        <span className={"o-tag "+(config.enabled?"on":"")}>{config.enabled?"每日 "+config.time:"定时已关闭"}</span>
      </div>
      <p>采集 {when25(snapshot ? snapshot.captured_at/1000 : undefined)}　接收 {when25(snapshot?.received_at)}</p>
      {state.coverage&&<p>{state.coverage}{state.hidden?" · 页面已隐藏":""}</p>}
      <small>按已保存配置预览 · 试发时标题会标注“试发”</small>
      <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{state.preview_text}</pre>
      {!ready&&<p className="o-alert">B 工位离线或未上报千牛清单能力，暂不可试发。</p>}
      <div className="o-actions">
        <button disabled={busy||dirty||!ready||config.target_group!=="北极星测试群"||data.paused}
          onClick={()=>save({op:"qianniuPrintTest",revision:config.revision,confirmFormal:!data.rooms.some(r=>r.name===config.target_group)},"已加入队列，请核对发送记录",
            "确认静默刷新千牛并向北极星测试群试发刷新后的清单？最多等待 28 秒，0 单不发送。")}>试发千牛清单</button>
        <small>{dirty?"请先保存设置":config.target_group!=="北极星测试群"?"试发仅限北极星测试群":config.target_group}</small>
      </div>
    </article>
    <article>
      <h3>群与发送规则</h3>
      <div className="o-pair">
        <label>目标群<select value={form.target_group} onChange={e=>set({...form,target_group:e.target.value})}>
          <option value="">未绑定</option>
          {state.groups.map(name=><option key={name}>{name}</option>)}
        </select></label>
        <label>每日时间（北京）<input type="time" value={form.time} onChange={e=>set({...form,time:e.target.value})}/></label>
        <label>过期分钟数<input type="number" min={5} max={30} value={form.stale_minutes} onChange={e=>set({...form,stale_minutes:+e.target.value})}/></label>
        <label>附言（最多 24 个汉字或中文标点）<input maxLength={24} value={form.note} onChange={e=>set({...form,note:e.target.value})}/></label>
      </div>
      <div className="o-actions">
        <label className="o-check"><input type="checkbox" checked={form.send_warnings} onChange={e=>set({...form,send_warnings:e.target.checked})}/>允许发送不全、过期及异常提醒</label>
        <label className="o-check"><input type="checkbox" checked={form.enabled} onChange={e=>set({...form,enabled:e.target.checked})}/>开启每日定时</label>
        <button className="primary" disabled={busy||!dirty}
          onClick={()=>save({op:"qianniuPrintSave",...form},"千牛清单设置已保存",
            form.enabled?"确认每日 "+form.time+" 向「"+form.target_group+"」发送千牛清单？":undefined)}>保存千牛设置</button>
      </div>
    </article>
    <article><h3>最近发送记录</h3>
      {!state.runs.length&&<p>暂无发送记录</p>}
      {state.runs.map(r=><p key={r.id}>{short(r.created_at)}　{r.is_test?"试发":"定时"} · {r.target_group}　{r.status==="skipped"?"已跳过":label(r.status)} {r.error}</p>)}
    </article>
  </div>
}

function WorkReminder({ data, busy, save, refresh, bag }: PanelProps & { bag:boolean; refresh: () => Promise<void> }) {
  const [editing,edit]=useState(false);
  const wr = bag ? data.bagReminder : data.workReminder;
  const capability = bag ? "bagSilkscreenReminder" : "reminderCycle";
  const scopes = bag ? [{value:"bag_only",label:"仅含提袋丝印工单"}] : REMINDER_SCOPES;
  const saved = wr?.config;
  const [form, setForm] = useState<ReminderConfig | undefined>(saved);
  const [skipText, setSkipText] = useState((saved?.skip || []).join("，"));
  const [mode, setMode] = useState<"test" | "formal">(saved?.formal ? "formal" : "test");
  const [testSlot, setTestSlot] = useState<ReminderSlotKey>("evening");
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewErr, setPreviewErr] = useState("");
  const [previewRes, setPreviewRes] = useState<{
    slot: ReminderSlotKey;
    bizDate: string;
    itemCount: number;
    wouldSkipZero: boolean;
    text: string;
  } | null>(null);
  const [formalConfirmOpen, setFormalConfirmOpen] = useState(false);

  useEffect(() => {
    if (!saved) return;
    setPreviewRes(null);
    setForm(saved);
    setSkipText((saved.skip || []).join("，"));
    setMode(saved.formal ? "formal" : "test");
  }, [saved?.revision, saved?.proved, saved?.pending, saved?.target_group]);

  if (!wr || !form || !saved) return <article><p>工作提醒数据加载中…</p></article>;

  const discoveredChoices = data.discovery.groups
    .filter((g) => g.room > 4 && g.mode !== "内部群" && g.mode !== "进货群")
    .map((g) => g.name);
  const binding=wr.binding||(!saved.formal?"test":saved.proved&&!saved.pending?"verified":"pending");
  const bindStatus=!saved.target_group?"未绑定":{verified:"正式群 · 已核实",test:"测试群",pending:"等待工位核实",invalid:"群绑定需复核"}[binding];
  function resetEdit(){
    setForm(saved);setMode(saved?.formal?"formal":"test");setSkipText((saved?.skip||[]).join("，"));
    edit(!editing);
  }

  function updateSlot(key: ReminderSlotKey, patch: Partial<ReminderSlotCfg>) {
    setForm((prev) =>
      prev ? { ...prev, slots: { ...prev.slots, [key]: { ...prev.slots[key], ...patch } } } : prev
    );
  }

  async function onSave() {
    if (!form) return;
    const skip = skipText.trim() ? skipText.trim().split(/[，,\s]+/).filter(Boolean) : [];
    const targetName = form.target_group.trim();
    const switchingFormal = targetName !== saved?.target_group;
    const question = switchingFormal
      ? `确认将工作提醒由「${saved?.target_group || "未绑定"}」改到「${targetName || "未绑定"}」？正式群需经工位核实后才能发送。`
      : form.enabled && !saved?.enabled && !REMINDER_TEST_ROOMS.includes(targetName)
        ? `确认开启向正式群「${targetName}」的定时工单提醒？`
        : undefined;
    const ok = await save(
      {
        op: bag ? "bagReminderSave" : "reminderSave",
        revision: form.revision,
        enabled: form.enabled,
        target_group: targetName,
        scope: form.scope,
        day_mode: form.day_mode,
        skip,
        slots: form.slots,
      },
      "工作提醒配置已保存",
      question
    );
    if (ok) {edit(false);await refresh();}
  }

  async function onPreview() {
    if (!form || previewBusy) return;
    setPreviewBusy(true);
    setPreviewErr("");
    try {
      const res = await request<{
        slot: ReminderSlotKey;
        bizDate: string;
        itemCount: number;
        wouldSkipZero: boolean;
        text: string;
      }>({
        op: bag ? "bagReminderPreview" : "reminderPreview",
        slot: testSlot,
      });
      setPreviewRes(res);
    } catch (e) {
      setPreviewErr((e as Error).message);
      setPreviewRes(null);
    } finally {
      setPreviewBusy(false);
    }
  }

  async function runTestSend(confirmFormal: boolean) {
    if (!saved) return;
    const slotName = slotLabel(testSlot);
    const ok = await save(
      {
        op: bag ? "bagReminderTest" : "reminderTest",
        revision: saved.revision,
        slot: testSlot,
        confirmFormal,
      },
      `已提交「${slotName}」试发至「${saved.target_group}」（独立试发键，不影响当日正式定时）`,
      confirmFormal ? undefined : `确认向「${saved.target_group}」试发一次「${slotName}」？`
    );
    setFormalConfirmOpen(false);
    if (ok) await refresh();
  }

  function slotLabel(k:ReminderSlotKey, time=saved?.slots[k].time){
    if(bag) return {evening:"傍晚汇总",night:"晚间清单",morning:"晨间排产"}[k];
    const hour=Number(time?.slice(0,2));
    return (hour<5?"凌晨":hour<11?"晨间":hour<14?"午间":hour<18?"下午":"晚间")+"提醒";
  }

  return (
    <div className="o-stack">
      <article>
        <div className="o-bar">
          <div><small>{bag?"提袋丝印定时提醒":saved.formal?"当前已绑定 UV 制作群":"当前 UV 测试群"}</small>
          <div className="o-actions"><h2>{saved.target_group || "尚未选择目标群"}</h2>
            <span className={"o-tag "+(binding==="verified"?"on":"warn")}>{bindStatus}</span>
            <span className={"o-tag "+(saved.enabled?"on":"")}>{saved.enabled?"提醒已开启":"提醒已关闭"}</span></div></div>
          <button className="primary" disabled={busy} onClick={resetEdit}>{editing?"取消修改":"修改群与时段"}</button>
        </div>
        <div className="n-grid">{[...REMINDER_SLOT_META].sort((a,b)=>saved.slots[a.key].time.localeCompare(saved.slots[b.key].time)).map(({key,desc})=>{
          const slot=saved.slots[key];
          return <div key={key}><div className="n-line"><b>{slotLabel(key)}</b><span className={"o-tag "+(slot.enabled&&saved.enabled?"on":"")}>{!slot.enabled?"关闭":saved.enabled?"开启":"总开关已关"}</span></div>
            <strong>{slot.time}</strong><small>{desc}</small></div>
        })}</div>
        <p>北京时间　·　{saved.day_mode==="daily"?"每天":"工作日"}　·　{scopes.find(x=>x.value===saved.scope)?.label}{saved.skip.length?"　·　跳过 "+saved.skip.join("、"):""}</p>
      </article>
      {!wr.env.ready && (
        <div className="o-alert" role="status">
          ERP 只读接口环境变量尚未就绪（接口地址：{wr.env.urlConfigured ? "已配置" : "未配置"}，鉴权 Token：{wr.env.tokenConfigured ? "已配置" : "未配置"}）。配置完成后可预览并试发。
        </div>
      )}
      {!data.device[capability] && (
        <div className="o-alert" role="status">
          当前 B 端尚未上报 <code>{capability}</code> 能力位，工作提醒任务将保持等待，不会下发给旧版 B 端。
        </div>
      )}
      {editing&&<article>
        <h3>修改群与时段</h3>
        <div className="o-pair">
          <div className="o-stack">
            <label className="o-check">
              <input
                type="checkbox"
                checked={form.enabled}
                onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
              />
              开启定时工作提醒总开关
            </label>
            <div className="o-stack o-box37">
              <h4>目标群设置</h4>
              <div className="o-actions">
                <button
                  type="button"
                  className={mode === "test" ? "primary" : ""}
                  onClick={() => {
                    setMode("test");
                    if (!REMINDER_TEST_ROOMS.includes(form.target_group)) {
                      setForm({ ...form, target_group: REMINDER_TEST_ROOMS[0] });
                    }
                  }}
                >
                  测试群（灰度）
                </button>
                <button
                  type="button"
                  className={mode === "formal" ? "primary" : ""}
                  onClick={() => {
                    setMode("formal");
                    if (REMINDER_TEST_ROOMS.includes(form.target_group)) {
                      setForm({ ...form, target_group: saved.formal?saved.target_group:"" });
                    }
                  }}
                >
                  正式工作群
                </button>
              </div>
              {mode === "test" ? (
                <label>
                  选择测试群
                  <select
                    value={form.target_group}
                    onChange={(e) => setForm({ ...form, target_group: e.target.value })}
                  >
                    {bag && <option value="">未绑定</option>}
                    {REMINDER_TEST_ROOMS.map((name) => (
                      <option key={name} value={name}>{name}</option>
                    ))}
                  </select>
                </label>
              ) : (
                <>
                  <label>
                    正式群全名（如：{bag?"提袋丝印制作群":"UV制作群"}）
                    <input
                      maxLength={24}
                      placeholder="填写企业微信群全名"
                      value={form.target_group}
                      onChange={(e) => setForm({ ...form, target_group: e.target.value })}
                    />
                  </label>
                  {!!discoveredChoices.length && (
                    <div className="o-actions">
                      <small>已发现群快选：</small>
                      {discoveredChoices.slice(0, 6).map((name) => (
                        <button
                          key={name}
                          type="button"
                          onClick={() => setForm({ ...form, target_group: name })}
                        >
                          {name}
                        </button>
                      ))}
                    </div>
                  )}
                  <small>
                    绑定正式群后自动归类为「工作群」（duty=false），彻底豁免夜间值班与白天客户群采集，需等待 B 端搜索核实（pending → proved）后生效。
                  </small>
                </>
              )}
            </div>

            <label>
              工单筛选口径
              <select
                disabled={bag} value={form.scope}
                onChange={(e) => setForm({ ...form, scope: e.target.value as ReminderConfig["scope"] })}
              >
                {scopes.map((s) => (
                  <option key={s.value} value={s.value}>{s.label}</option>
                ))}
              </select>
            </label>

            <div className="o-pair">
              <label>
                生效日策略
                <select
                  value={form.day_mode}
                  onChange={(e) => setForm({ ...form, day_mode: e.target.value as ReminderConfig["day_mode"] })}
                >
                  <option value="daily">每日生效（默认）</option>
                  <option value="workdays">仅工作日（周一至周五）</option>
                </select>
              </label>
              <p>按下单时间展示最早的 15 条未完成明细，其余请在「肆计包装」小程序查看。</p>
            </div>

            <label>
              停发日期列表（YYYY-MM-DD，多个用逗号或空格隔开）
              <input
                placeholder="例如：2027-01-01，2027-02-05"
                value={skipText}
                onChange={(e) => setSkipText(e.target.value)}
              />
            </label>
          </div>

          <div className="o-stack">
            <h4>三段定时配置（北京时间 00:00~23:59）</h4>
            {REMINDER_SLOT_META.map(({ key, desc }) => {
              const sc = form.slots[key];
              return (
                <div key={key} className="o-slot37">
                  <div className="o-bar">
                    <label className="o-check">
                      <input
                        type="checkbox"
                        checked={sc.enabled}
                        onChange={(e) => updateSlot(key, { enabled: e.target.checked })}
                      />
                      <b>{slotLabel(key,sc.time)}</b>
                    </label>
                    <input
                      aria-label={slotLabel(key, sc.time) + "时间"}
                      type="time"
                      value={sc.time}
                      onChange={(e) => updateSlot(key, { time: e.target.value })}
                    />
                  </div>
                  <div className="o-bar">
                    <small>{desc}</small>
                    <label className="o-check">
                      <input
                        type="checkbox"
                        checked={sc.skip_zero}
                        onChange={(e) => updateSlot(key, { skip_zero: e.target.checked })}
                      />
                      0 单静音跳过
                    </label>
                  </div>
                </div>
              );
            })}
            <button className="primary" disabled={busy || ((!bag || form.enabled || mode==="formal") && !form.target_group.trim())} onClick={onSave}>
              保存工作提醒设置
            </button>
          </div>
        </div>
      </article>}

      <details className="o-preview-fold"><summary>文案预览与手动试发</summary><article>
        <div className="o-bar">
          <h3>文案预览与手动试发 <small>预览与试发使用已保存配置和上海当前时间。手动试发使用独立前缀，不占用当日正式幂等键</small></h3>
          <div className="o-actions">
            <select
              aria-label="试发时段"
              value={testSlot}
              disabled={previewBusy || busy}
              onChange={(e) => {
                setTestSlot(e.target.value as ReminderSlotKey);
                setPreviewRes(null);
                setPreviewErr("");
                setFormalConfirmOpen(false);
              }}
            >
              {REMINDER_SLOT_META.map((m) => (
                <option key={m.key} value={m.key}>{slotLabel(m.key)}</option>
              ))}
            </select>
            <button disabled={busy || previewBusy} onClick={onPreview}>
              {previewBusy ? "读取中…" : "预览文案"}
            </button>
            <button
              className="primary"
              disabled={busy || !saved.target_group || (saved.formal && (!saved.proved || !!saved.pending))}
              onClick={() => {
                if (saved.formal) setFormalConfirmOpen(true);
                else void runTestSend(false);
              }}
            >
              立即试发一次
            </button>
          </div>
        </div>
        {previewErr && <div className="o-alert" role="alert">{previewErr}</div>}
        {previewRes ? (
          <div>
            <small>
              业务日期 {previewRes.bizDate}　·　{slotLabel(previewRes.slot)}　·　命中 {previewRes.itemCount} 单
              {previewRes.wouldSkipZero ? "（当前为 0 单，正式定时将安静跳过）" : ""}
            </small>
            <pre>{previewRes.text}</pre>
          </div>
        ) : (
          <p>点击「预览文案」实时读取 ERP 只读汇总并校验消息格式（不入队、不发送）。</p>
        )}
      </article></details>

      <article>
        <div className="o-bar">
          <h3>最近执行记录 <small>最近 30 条</small></h3>
        </div>
        {!wr.runs.length && <div className="o-empty">暂无工作提醒执行记录</div>}
        {wr.runs.map((r) => {
          const isErr = r.status === "erp_failed" || r.status === "failed" || r.status === "expired";
          const isOk = r.status === "confirmed" || r.status === "verified" || r.status === "skipped_zero";
          const statusText =
            (REMINDER_STATUS[r.status] || r.status) +
            (r.jobState && r.jobState !== r.status ? ` · ${label(r.jobState)}` : "");
          return (
            <details key={r.id}>
              <summary className="o-run37">
                <small>{short(r.createdAt)}</small>
                <span>{r.bizDate}</span>
                <b>{slotLabel(r.slot,new Date(r.createdAt*1000).toLocaleTimeString("en-GB",{timeZone:"Asia/Shanghai"}))}</b>
                <span className="o-tag">{r.isTest ? "试发" : "正式"}</span>
                <span>{r.targetGroup}</span>
                <span>{r.itemCount} 单</span>
                <span className={"o-tag " + (isErr ? "danger" : isOk ? "on" : "warn")}>{statusText}</span>
                <ChevronDown size={15} />
              </summary>
              <section className="o-detail">
                <div>
                  <p>
                    记录键 {r.id}　口径 {r.scope}　拉取次数 {r.attempts}
                    {r.jobId ? `　关联任务 ${r.jobId.slice(0, 10)}` : ""}
                  </p>
                  {r.error && <p className="o-red">原因：{r.error}</p>}
                  {r.jobReason && r.jobReason !== r.error && <p>任务说明：{r.jobReason}</p>}
                  {r.previewText && <pre>{r.previewText}</pre>}
                </div>
              </section>
            </details>
          );
        })}
      </article>

      {formalConfirmOpen && (
        <div className="o-overlay">
          <section role="dialog" aria-modal="true" aria-label="正式群试发二次确认" className="o-modal">
            <div className="o-bar">
              <h3>向正式工作群试发二次确认</h3>
            </div>
            <p>
              当前目标群为正式群 <b>「{saved.target_group}」</b>，试发「{slotLabel(testSlot)}」将由 B 端实际发送消息至该企微群（带「（试发）」标识，且不占用当日正式幂等键）。
            </p>
            <p className="o-red">请再次确认当前适合在正式群发出试发消息，避免误触打扰生产同事。</p>
            <div className="o-actions">
              <button disabled={busy} onClick={() => setFormalConfirmOpen(false)}>取消</button>
              <button className="primary" disabled={busy} onClick={() => void runTestSend(true)}>
                确认向正式群试发
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
