import { useEffect, useState } from "react";
import { Monitor, History, Link2, Pause, Play, RefreshCw, ShieldCheck } from "lucide-react";
import "./polaris.css";

type Rule = {station:string;revision:number;minutes:number;paused:number};
type Device = Rule & {local_pause:number;seen:number;applied:number;applied_at:number;desktop:string;version:string;waiting:number;previews:number;revoked:number;error:string};
type Change = Rule & {stamp:number;actor:number};
type Summary={devices:Device[];now:number;history:Change[]};
const when=(v:number)=>v?new Date(v*1000).toLocaleString("zh-CN",{hour12:false}):"尚无记录";
async function api<T>(path:string,body?:object):Promise<T>{
  const res=await fetch("/api/polaris/"+path,{method:body?"POST":"GET",credentials:"same-origin",
    cache:"no-store",headers:{"X-Polaris-Admin":"1","Content-Type":"application/json"},
    body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(9000)});
  if(!res.ok) throw new Error(res.status===409?"配置已被更改，请重新查看最新版本。":res.status===403?"仅网站管理员可以管理设备，请重新登录。":"服务暂时不可用，请稍后刷新。");
  return res.json();
}

function DevicePanel({device:d,history,now,save,active}:{device:Device;history:Change[];now:number;save:(path:string,body:object)=>Promise<void>;active:boolean}){
  const [draft,setDraft]=useState<{value:string;base:number}|null>(null);
  const minutes=draft?.value??String(d.minutes);
  const base=draft?.base??d.revision;
  const stale=base!==d.revision;
  const dirty=String(d.minutes)!==minutes;
  const online=d.seen>0 && now-d.seen<=45;
  const valid=Number.isInteger(+minutes)&&+minutes>=1&&+minutes<=120;
  const paused=!!d.paused;
  function change(m:number,p:boolean){
    if(!window.confirm("站点 "+d.station+" · 新问题等待 "+m+" 分钟，网站"+(p?"暂停":"允许模拟演练")+"。确认发布？"))return;
    void save("rules",{station:d.station,minutes:m,paused:p,base_revision:d.revision});
  }
  return <article className="pl-card">
    <div className="pl-line"><h2><Monitor size={20}/>站点 {d.station}</h2>
    <div className="pl-line"><span className={online?"pl-green":"pl-warn"}>{online?"在线":"离线"}</span>
    <button disabled={active} className={paused?"":"pl-danger"} onClick={()=>change(d.minutes,!paused)}>{paused?<Play size={15}/>:<Pause size={15}/>}{paused?"解除网站暂停":"网站暂停"}</button></div></div>
    <div className="pl-grid">
      <div><small>应用版本</small><strong>{d.version?"v"+d.version:"等待首次连接"}</strong></div>
      <div><small>员工桌面</small><strong>{!online?"状态未知":d.desktop==="online"?"应用已打开":d.desktop==="locked"?"已锁屏":"未打开"}</strong></div>
      <div><small>网站规则</small><strong>第 {d.revision} 版 · {paused?"暂停":"允许"}</strong></div>
      <div><small>设备回执</small><strong>{d.error?"应用失败":d.applied===d.revision?"已生效":"待同步"} · 第 {d.applied} 版</strong></div>
    </div>
    {!!d.local_pause&&<p className="pl-alert">本机已暂停，只能在 B 电脑解除。网站恢复不会解除本机暂停。</p>}
    {!!d.error&&<p className="pl-alert">{d.error==="invalid"?"规则校验失败，已保留上个可用版本。":"请检查 B 电脑的凭据或本机存储。"}</p>}
    <p>最近心跳 {when(d.seen)}　·　规则回执 {when(d.applied_at)}</p>
    <p>模拟会话等待 {d.waiting} 条　·　待确认预览 {d.previews} 条　·　企业微信和千牛均未连接</p>
    <div className="pl-divider"/>
    <h3>客服规则</h3>
    <div className="pl-line"><label>无人接待时等待 <input aria-label="等待分钟" type="number" min="1" max="120" value={minutes} onChange={e=>setDraft({value:e.target.value,base})}/> 分钟</label>
      <button className="pl-primary" disabled={active||!valid||stale||!dirty} onClick={()=>change(+minutes,paused)}>发布规则</button></div>
    <p>仅影响新提问。已有倒计时保持原截止时间，员工先答会取消等待。</p>
    {stale&&<div className="pl-line pl-alert">网站已更新至第 {d.revision} 版（{d.minutes} 分钟）<button onClick={()=>{setDraft(null)}}>载入最新版</button></div>}
    {!valid&&<p className="pl-alert">请输入 1 至 120 的整数。</p>}
    <div className="pl-divider"/>
    <h3><History size={16}/>发布记录</h3>
    {history.slice(0,5).map(h=><div key={h.revision} className="pl-record"><b>第 {h.revision} 版</b><span>{h.minutes} 分钟 · {h.paused?"暂停":"允许"}</span><small>{when(h.stamp)} · {h.actor?"管理员 #"+h.actor:"部署"}</small>
      {h.revision!==d.revision&&<button disabled={active||stale} onClick={()=>change(h.minutes,!!h.paused)}>按此版发布</button>}</div>)}
    <details><summary>设备授权管理</summary><p>吊销后设备将停止接收设置，本机模拟数据保留。</p><button className="pl-danger" disabled={active} onClick={()=>{if(window.confirm("确认吊销站点 "+d.station+" 的授权？"))void save("revoke",{station:d.station});}}>吊销设备</button></details>
  </article>;
}

export function PolarisPage(){
 const [data,setData]=useState<Summary|null>(null);
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 const [code,setCode]=useState("");
 const [refresh,setRefresh]=useState(0);
 const [stamp,setStamp]=useState<Record<string,number>>({});
 useEffect(()=>{
    let live=true,timer=0;
    async function read(){
      try{const s=await api<Summary>("overview");if(live){setData(s);setError("")}}
      catch(e){if(live)setError(e instanceof Error?e.message:"请求失败")}
      finally{if(live) timer=window.setTimeout(read,6000)}
    }
    void read();
    return ()=>{live=false;window.clearTimeout(timer)};
 },[refresh]);
 useEffect(()=>{if(!code)return;const t=window.setTimeout(()=>setCode(""),300000);return ()=>window.clearTimeout(t)},[code]);
 async function save(path:string,body:object){
   setBusy(true);
   try{
     const r=await api<{code?:string}>(path,body);
     setCode(r.code||"");
     if(path==="rules"&&"station" in body){const id=String(body.station);setStamp(n=>({...n,[id]:(n[id]||0)+1}))}
     setRefresh(n=>n+1);
   }catch(e){window.alert(e instanceof Error?e.message:"操作失败");setRefresh(n=>n+1)}
   finally{setBusy(false)}
 }
 const devices=data?.devices.filter(d=>!d.revoked);
 return <main className="pl-main">
   <div className="pl-line"><h2><ShieldCheck size={19}/>模拟演练</h2><div className="pl-line">
   <button onClick={()=>setRefresh(n=>n+1)}><RefreshCw size={15}/>刷新</button>
   <button className="pl-primary" disabled={busy||!!error} onClick={()=>void save("codes",{})}><Link2 size={16}/>配对设备</button></div></div>
   {code&&<div className="pl-card"><b>5 分钟内在 B 电脑输入一次性配对码</b><div className="pl-line"><code>{code}</code><button onClick={()=>setCode("")}>隐藏</button></div></div>}
   {error?<div className="pl-card pl-alert" role="alert">{error}</div>:!data?<p>正在读取设备…</p>:devices?.length?devices.map(d=><DevicePanel key={d.station+"-"+(stamp[d.station]||0)} device={d} active={busy} save={save} now={data.now} history={data.history.filter(h=>h.station===d.station)}/>):<div className="pl-card">尚未连接设备，请先生成配对码。</div>}
 </main>;
}
