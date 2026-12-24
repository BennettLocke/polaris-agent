import { useEffect, useRef, useState } from "react";
import { Bell, CalendarClock, Check, ChevronDown, ClipboardList, Pause, Play, RefreshCw, Search, Store, TriangleAlert, Users } from "lucide-react";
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
type Part = { id: string; room: number; vendor: number; text: string; center31?:{group:string}; supplier?:{group:string}; ref: string; kind: string };
type Job = {
  id: string;
  batch: string;
  ord: string;
  tag: string;
  editorSince?:number;
  editorDue?:number;
  editorClosed?:number;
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
type Report33={day:string;at:number;sent:number;waiting:number;failed:number;missing:number;mismatch:number;duplicate:number;total:number;notices:number;excluded:number};
type Assurance33={daily:boolean;today:string;reports:Report33[];last:{state?:string;updated?:number};retry:number;alert:string;since:number;auditOK:boolean};
export type Data = {
  week34?:Week34;
  learning35?:Learning35;
  assurance:Assurance33;
  duty:Shift;
  discovery:Directory25;
  center: Center;
  parallel: Pilot;
  rooms: Room[];
  vendors: Record<number, string>;
  base: number;
  paused: boolean;
  now: number;
  device: { at?: number; version?: string; health33?:{v?:string;age?:number;pending?:number;restarts?:number;uptime?:number} };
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
    signal: AbortSignal.timeout(12000),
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
  busy:"请检查草稿或输入框",title:"等待识别群聊，请保持企微在已确认的群聊",layout:"等待窗口稳定",ready:"企微正在观察",input:"等待空闲",
  draft:"输入框有草稿",stopped:"B 已停止",blocked:"请检查 B 提示",waiting:"正在复核",scroll:"请回到聊天底部",unknown:"等待桌面状态",
};
type Seen25={room:number;name:string;mode:string;revision:number;staff?:string[];first:number;duty:boolean;
  proof?:string;badge?:number;checked?:number;latest?:number;status?:string;unread?:boolean;bursts?:number};
type Directory25={groups:Seen25[];scan:{at?:number;dots?:number;nav?:{direct:number;unknown:number;paused:number;detail:[number,string,string,number][]};other?:number;skipped?:number;total?:number;page?:number;full?:boolean}};
const when25=(t?:number)=>t?stamp(t):"—";

export type Save=(body:object,notice:string,question?:string)=>Promise<boolean>;
export type PanelProps={data:Data;save:Save;busy:boolean};
const tabs=["通知记录","进货管理","内部通知","群聊与值班","异常处理"];
const icons=[ClipboardList,Store,Bell,Users,TriangleAlert];
const roomName=(d:Data,n:number)=>d.discovery.groups.find(g=>g.room===n)?.name||d.rooms[n-1]?.name||"群名待核对";
const label=(s:string)=>states[s]||s;
const target=(d:Data,j:Job)=>j.data.center31?.group||j.data.supplier?.group||roomName(d,j.data.room);
const short=(s:number)=>stamp(s).replace(/^\d{4}[/.-]/,"");
export default function PurchasePage({visible}:{visible:boolean}){
  const [data,set]=useState<Data>(), [tab,view]=useState(0), [vendor,select]=useState(0);
  const [busy,wait]=useState(false),[error,warn]=useState(""),[info,say]=useState("");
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
    try{await request(body);say(notice);return true}
    catch(e){warn((e as Error).message);return false}
    finally{wait(false)}
  };
  const online=!!data?.device.at && data.now-data.device.at<22;
  const desk=data?.duty.desktop;
  const monitor=data?.assurance,h=data?.device.health33;
  const props=data&&{data,busy,save};
  return <section className="ops31">
    <header className="o-head"><div><h2>通知中心</h2>
      <div className="o-meta"><span className={"o-dot "+(online?"":"down")}/>B {online?"在线":"离线"}
        {h?.v&&<span>v{h.v}</span>}
        {online&&desk?.status&&<span>{deskStates[desk.status]||"等待复核"}</span>}
        {data&&<span>更新于 {stamp(data.now).split(" ").pop()}</span>}</div></div>
      <div className="o-actions">
        <button aria-label="刷新通知记录" title="刷新" disabled={busy} onClick={refresh}><RefreshCw size={16}/></button>
        {data&&<button className={data.paused?"primary":""} disabled={busy}
          onClick={()=>save({op:"pause",value:!data.paused},data.paused?"队列已恢复":"队列已暂停",data.paused?"恢复后将发送有效期内的待发通知，继续吗？":"暂停发送和值班？已提交的消息可能仍会送达。")}>
          {data.paused?<Play size={15}/>:<Pause size={15}/>}{data.paused?"恢复队列":"暂停队列"}</button>}
      </div>
    </header>
    <nav>{tabs.map((name,i)=>{const Icon=icons[i];return <button key={name} disabled={busy} aria-pressed={tab===i} onClick={()=>go(i)}><Icon size={17}/>{name}
      {i===4&&!!data?.center.openCount&&<b className="o-num">{data.center.openCount}</b>}</button>})}</nav>
    {monitor?.alert&&<div className="o-alert" role="status">{monitor.alert}　从 {short(monitor.since)} 起，请检查{monitor.alert==="设备离线"?" B 的电源、网络和北极星程序。离线期间企微无法发送提醒。":"工位与异常记录。已提交的通知不会重发。"}</div>}
    {data?.paused&&<div className="o-alert">队列已暂停，恢复后才会继续核实群名和处理通知。</div>}
    {fetchError&&<div className="o-alert">{fetchError}</div>}
    {error&&<div role="alert" className="o-alert">{error}<button onClick={()=>warn("")}>知道了</button></div>}
    {info&&<div role="status" className="o-info"><Check size={16}/>{info}</div>}
    {!props&&!error&&<p>正在加载通知…</p>}
    {props&&<div key={tab}>
      {tab===0&&<Records {...props}/>}
      {tab===1&&<Suppliers {...props} key={vendor} initialVendor={vendor}/>}
      {tab===2&&<Internal {...props}/>}
      {tab===3&&<Duty {...props}/>}
      {tab===4&&<Cases {...props} go={go}/>}
    </div>}
  </section>
}
function Records({data,busy,save}:PanelProps){
  const [text,find]=useState(""),[filter,pick]=useState("全部");
  const tags:Record<string,string[]>={"待发送":["queued","reserved","submitted"],"待核对":["review"],"已送达":["confirmed","verified"],"未发送":["lookup_failed","cancelled","expired","unsent"]};
  const rows=data.jobs.filter(j=>(filter==="全部"||tags[filter]?.includes(j.reason==="已人工发送"?"verified":j.state))&&
    [target(data,j),j.data.ref,j.data.kind,j.data.text,data.vendors[j.data.vendor],j.ord].join(" ").toLowerCase().includes(text.trim().toLowerCase()));
  const t=data.today;
  return <>
    <div className="o-stats">{[["今日通知",t.total],["已送达",t.sent],["待发送",t.waiting],["待核对",t.review],["发送异常",t.failed]].map(([name,n])=>
      <div key={name}><span>{name}</span><b>{n}</b></div>)}</div>
    <Reconciliation data={data}/>
    {data.week34&&<Week data={data} week={data.week34}/>}
    <article><div className="o-bar"><h3>最近通知 <small>最近 100 条</small></h3><div className="o-actions">
      <label className="o-search"><Search size={16}/><input placeholder="查编号、厂家或群名" value={text} onChange={e=>find(e.target.value)}/></label>
      <select aria-label="发送状态" value={filter} onChange={e=>pick(e.target.value)}>{["全部",...Object.keys(tags)].map(k=><option key={k}>{k}</option>)}</select>
    </div></div>
    {!rows.length&&<div className="o-empty">暂无匹配通知</div>}
    {rows.map(j=><details key={j.id}><summary className="o-record">
      <small>{short(j.created)}</small><b>{j.data.kind}</b><span>{target(data,j)}</span>
      <span className="o-clip">{j.data.text.replace(/\n/g,"　")}</span>
      <span className={"o-tag "+(tags["已送达"].includes(j.state)?"on":j.state==="review"||tags["未发送"].includes(j.state)?"warn":"")}>{j.reason==="已人工发送"?j.reason:label(j.state)}</span><ChevronDown size={15}/></summary>
      <section className="o-detail"><div><p>通知编号 {j.data.ref}　{data.vendors[j.data.vendor]}　{j.reason}</p><pre>{j.data.text}</pre></div>
      <div className="o-actions">
        {j.editorSince && !j.editorClosed ? <>
          <span>自 {short(j.editorSince)} 占用 {j.state==="queued"&&j.editorDue?" · "+short(j.editorDue)+" 复查":""}</span>
          <button disabled={busy} onClick={()=>save({op:"editorHandled",id:j.id,tag:j.tag,since:j.editorSince},
            "已停止告警","仅停止本次手机告警，排队任务仍会复查。已补发请选「已人工发送」。")}>已处理</button>
        </>:null}
        {j.data.vendor && ["queued","review","reserved","submitted"].includes(j.state) ?
          <button disabled={busy} onClick={()=>{
            const freeze=["reserved","submitted"].includes(j.state);
            save({op:"manualSent",id:j.id,room:j.data.room,rev:j.rev,tag:j.tag,state:j.state},
              freeze?"已冻结，请核对在途点击与草稿":"已核销全部明细",
              freeze?"可能正在发送。先冻结并核对，切勿重复补发。":"确认已人工发送「"+j.data.ref+"」全部明细？请逐项核对厂家群、数量和正文。")
          }}>{["reserved","submitted"].includes(j.state)?"冻结核对":"已人工发送"}</button>:null}
        {(j.state==="queued"?["cancel"]:j.state==="review"?["verified","unsent"]:[]).map(op=>{
        const name=op==="cancel"?"取消发送":op==="verified"?"确认已发送":"确认未发送";
        return <button key={op} disabled={busy} onClick={()=>save({op,id:j.id},"通知状态已更新",name+"「"+j.data.ref+"」？请先核对群内实际消息。")}>{name}</button>})}</div>
      </section></details>)}</article>
  </>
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
function Cases({data,busy,save,go}:PanelProps&{go:(t:number,id?:number)=>void}){
  const [page,set]=useState<{rows:Fault[],offset:number}>(),[all,toggle]=useState(false),[err,warn]=useState("");
  const offset=page?.offset||0,items=page?.rows||data.center.cases;
  const rows=items.filter(x=>all||x.state==="待处理");
  async function load(offset:number){
    if(!offset){set(undefined);return}
    try{warn("");const list=await request<{rows:Fault[]}>({op:"caseList",offset});set({...list,offset})}catch(e){warn((e as Error).message)}
  }
  return <article><div className="o-bar"><h3>异常处理 <small>待处理 {data.center.openCount}</small></h3>
    <button onClick={()=>{toggle(!all);set(undefined)}}>{all?"只看待处理":"查看全部异常"}</button></div>
    {err&&<p role="alert">{err}</p>}
    {rows.map(x=><div className="o-row" key={x.id}><div><b>{x.reason}　{x.ref}</b>
      <p>{[data.vendors[x.vendor],x.title,x.color,x.qty,x.warehouse].filter(Boolean).join("　")}</p>
      <small>{short(x.created)}　{x.state}　{x.delivery?"内部提醒 · "+label(x.delivery):""}</small></div>
      {x.state==="待处理"&&<div className="o-actions">{x.jobState==="review"?<button onClick={()=>go(0)}>核对原通知</button>:<>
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
      <span className={"o-tag "+(saved.active?"on":"")}>{!saved.enabled?"已关闭":!saved.active?"时段外或已暂停":["0.35.0","0.35.1","0.35.2","0.35.3"].includes(data.device.health33?.v||"")&&data.now-(data.device.at||0)<22?"观察已开启":"等待 B 连接"}</span></div>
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
