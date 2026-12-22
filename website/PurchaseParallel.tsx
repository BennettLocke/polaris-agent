import { useEffect, useState } from "react";
import { ChevronRight, FileText, Search, X } from "lucide-react";
import type { PanelProps } from "./PurchasePage";

type Recipe={template:string;note:string;arrival:string};
type Rule=Recipe&{group:string;mode:string;formal?:boolean;pending?:string;inherit:boolean;enableOnProof?:boolean};
export type Pilot={routes:Record<number,Rule>;default:Recipe;pulse:{ok?:boolean;at?:number}};
const on=(r?:Rule)=>!!r&&["sales","all"].includes(r.mode);
const kind=(r?:Rule)=>!r?"未绑定":r.pending?"待核实":on(r)?"已开启":"已暂停";
type Props=PanelProps&{initialVendor:number};
export default function Suppliers(props:Props){
  const {data:d,initialVendor,busy,save}=props;
  const [selected,select]=useState<number|null>(initialVendor||null);
  const [q,query]=useState(""),[filter,pick]=useState("全部厂家");
  const routes=d.parallel.routes;
  const rows=Object.entries(d.vendors).map(([k,v])=>({id:+k,name:v,r:routes[+k]}))
    .sort((a,b)=>Number(!!b.r)-Number(!!a.r)||a.name.localeCompare(b.name,"zh-CN"))
    .filter(({name,r})=>(filter==="全部厂家"||filter===kind(r))&&[name,r?.group].join(" ").toLowerCase().includes(q.toLowerCase().trim()));
  const pulse=d.parallel.pulse;
  const live=pulse.ok&&pulse.at&&d.now-pulse.at<65;
  return <article>
    <div className="o-bar"><h3>厂家与进货群 <small>{Object.keys(d.vendors).length} 家</small></h3>
      <button onClick={()=>select(0)}><FileText size={16}/>通用模板</button>
    </div>
    <div className="o-bar"><div className="o-actions"><label className="o-search"><Search size={16}/><input value={q} onChange={e=>query(e.target.value)} placeholder="搜索厂家或进货群"/></label>
      <select value={filter} aria-label="绑定状态" onChange={e=>pick(e.target.value)}>{["全部厂家","已开启","待核实","已暂停","未绑定"].map(x=><option key={x}>{x}</option>)}</select></div>
      <small className={live?"o-live":""}>{live?"进货跟踪正常":"等待进货扫描"}</small>
    </div>
    <div className="o-vendor o-thead"><span>厂家</span><span>企业微信群</span><span>通知模板</span><span>自动通知</span><span>操作</span></div>
    {rows.map(({id,name,r})=><div key={id} className="o-vendor">
      <b>{name}</b><span>{r?.group||"未绑定"}{!!r&&!r.formal&&<small>保留原绑定，仍带试发标记</small>}</span>
      <span>{!r?"—":r.inherit?"通用":"独立"}</span>
      <span>{r&&!r.pending?<button className="o-switch" role="switch" aria-checked={on(r)} disabled={busy}
        aria-label={name+"自动通知"} onClick={()=>save({op:"supplier31",base:d.base,vendor:id,enabled:!on(r),group:r.group,inherit:r.inherit,note:r.note,arrival:r.arrival},
        "已更新"+name+"的自动通知",(on(r)?"暂停":"开启")+name+"发往「"+r.group+"」的进货通知？恢复后仅处理新进货。")}><i/>{kind(r)}</button>:<small>{r?.pending?"等待 B 核实":"—"}</small>}</span>
      <button className="o-link" aria-label={name+(r?"编辑":"绑定")} onClick={()=>select(id)}>{r?"编辑":"绑定"}<ChevronRight size={15}/></button>
    </div>)}
    {!rows.length&&<div className="o-empty">未找到匹配的厂家</div>}
    {selected!==null&&<Editor key={selected} {...props} id={selected} close={()=>select(null)}/>}
  </article>
}

function Editor({id,close,data:d,save,busy}:Props&{id:number;close:()=>void}){
  const r=d.parallel.routes[id],general=d.parallel.default;
  const [base]=useState(d.base),[group,choose]=useState(r?.group||""),[inherit,useGeneral]=useState(!!id&&(!r||r.inherit));
  const [enabled,enable]=useState(r?r.pending?r.enableOnProof!==false:on(r):true);
  const [note,remarks]=useState((r||general).note),[arrival,arrive]=useState((r||general).arrival);
  const recipe=inherit?general:{note,arrival},name=group.trim(),replacing=id>0 && name!==r?.group;
  const reserved=replacing&&d.discovery.groups.some(g=>g.name===name&&(g.room<=4||g.mode==="内部群"));
  const problem=base!==d.base?"配置已更新，请关闭后重新打开":reserved?"请选择厂家群，不能使用内部群或原试发群":id&&!name?"请填写企业微信群全名":!inherit&&note.length+arrival.length>8?"备注和到货时间合计最多 8 个字":"";
  useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==="Escape"&&!busy)close()};document.addEventListener("keydown",key);return ()=>document.removeEventListener("keydown",key)},[close,busy]);
  async function submit(){
    const message=!id?"通用模板已更新":replacing?"已保存，B 会自动核实群聊。核实前的进货请人工处理。":"厂家设置已保存";
    const prompt=replacing&&r?"将「"+r.group+"」替换为「"+name+"」？旧绑定立即停止，核实后仅处理新进货。":!id?"将更新所有沿用通用模板的厂家，确认保存？":undefined;
    if(await save({op:"supplier31",base,vendor:id,group:name,enabled,inherit,note,arrival},message,prompt))close()
  }
  return <div className="o-overlay"><section role="dialog" aria-modal="true" aria-label="进货设置" className="o-modal">
    <div className="o-bar"><h3>{id?d.vendors[id]:"通用进货模板"}</h3><button aria-label="关闭" disabled={busy} onClick={close}><X size={17}/></button></div>
    {!!id&&<>
      <label>企业微信群全名<input autoFocus value={group} onChange={e=>choose(e.target.value)} maxLength={24} placeholder="填写厂家群全名"/></label>
      <small>{!replacing&&r&&!r.formal?"原群继续使用试发标记。改填正式群名并保存即可切换。":"B 将自动搜索核实。仅处理核实后的开单补货和单独进货，进货群不参与下班回复。"}</small>
      <label className="o-check"><input type="checkbox" checked={enabled} onChange={e=>enable(e.target.checked)}/>自动发送新进货通知</label>
      <label className="o-check"><input type="checkbox" checked={inherit} onChange={e=>useGeneral(e.target.checked)}/>沿用通用模板</label>
    </>}
    {!inherit&&<div className="o-pair"><label>进货备注<input maxLength={8} value={note} placeholder="可留空" onChange={e=>remarks(e.target.value)}/></label><label>到货时间<input maxLength={8} value={arrival} placeholder="可留空" onChange={e=>arrive(e.target.value)}/></label></div>}
    <div><h4>消息预览</h4><pre>{"商品：刻度半斤\n颜色：红色\n进货：3件\n备注："+["送至百鑫",recipe.note,recipe.arrival].filter(Boolean).join("，")+(!replacing&&r&&!r.formal?"（测试2201，请勿备货）":"（单号2201）")}</pre>
    <small>示例中的商品、颜色、数量和送达仓库将从进货单读取。</small></div>
    {problem&&<small>{problem}</small>}
    <div className="o-actions">
      {r?.formal&&<button className="o-danger" disabled={busy} onClick={async()=>{if(await save({op:"bind30",vendor:id,group:"",base},"已解除绑定","解除「"+r.group+"」绑定并恢复客户群值班规则？"))close()}}>解除绑定</button>}
      <button disabled={busy} onClick={close}>取消</button>
      <button className="primary" disabled={busy||!!problem} onClick={submit}>{replacing&&enabled?"保存并自动启用":"保存设置"}</button>
    </div>
  </section></div>
}
