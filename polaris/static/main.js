'use strict';
const $ = id => document.getElementById(id);
const pages = {home:'运行工作台', tasks:'任务记录', skills:'技能中心', system:'运行诊断'};
const statuses = {preview:'待确认', review:'待核对', simulated:'已模拟', cancelled:'已撤销', closed:'已关闭', sending:'处理中'};
const icons={
  home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  tasks:'M5 4h14v17H5zM9 2h6v4H9zM9 11h6M9 15h5',
  skills:'M12 2l9 5-9 5-9-5zM3 12l9 5 9-5M3 17l9 5 9-5',
  system:'M2 12h5l3-8 4 16 3-8h5',
  box:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  check:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M8 12l3 3 5-6',
  review:'M12 8v5M12 17h.01M3 20L12 3l9 17z',
  arrow:'M4 12h16m-6-6 6 6-6 6', pause:'M8 5v14M16 5v14', play:'M6 4l14 8-14 8Z',
  chat:'M3 5h18v13H9l-5 3 1-3H3zM8 10h8m-8 4h5',
  desktop:'M2 4h20v13H2zM12 17v4M8 21h8',
  x:'M6 6l12 12M6 18L18 6',
};
const icon=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const time=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour12:false});
const pad=i=>'#'+String(i).padStart(4,'0');
const badge=t=>`<span class="chip ${t.status}">${statuses[t.status]}</span>`;
const skillTitle=t=>s.skills.find(x=>x.id===t.skill)?.title||esc(t.skill);
const label=t=>s.targets[t.target]||'未绑定厂家群';
const demo=(key,title,cls='')=>`<button data-demo="${key}" class="${cls}">${title}</button>`;
const setting=(key,title)=>`<button data-set="${key}">${title}</button>`;
let s, current='home', filter='', query='', busy=false, selected=null, noticeTimer, token='';
function notify(txt){
  $('notice').textContent=txt;
  $('notice').hidden=false;
  clearTimeout(noticeTimer);
  noticeTimer=setTimeout(()=>$('notice').hidden=true,3700);
}
async function request(path,body){
  const headers={'X-Polaris':'1','Content-Type':'application/json'};
  if(token) headers.Authorization='Bearer '+token;
  const r=await fetch('/api/'+path,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});
  if(r.status===401){
    if(!$('auth').open) $('auth').showModal();
    else $('authErr').textContent='访问码无效';
    throw Error('请登录');
  }
  const data=await r.json();
  if(!r.ok) throw Error(typeof data.detail==='string'?data.detail:'输入有误，请检查设置');
  return data;
}
function stats(){
  const number=key=>s.tasks.filter(t=>t.status===key).length;
  return `<div class="stats">${[
    ['tasks','全部任务',s.tasks.length,''],['clock','等待确认',number('preview'),'preview'],
    ['review','待人工核对',number('review'),'review'],['check','模拟回执',s.outbox_count,'simulated']
  ].map(([i,n,v,k])=>`<button class="stat ${i}" data-filter="${k}"><i>${icon(i)}</i><span>${n}<strong>${v}</strong></span></button>`).join('')}</div>`;
}
function taskRows(list,empty){
  if(!list.length)return `<div class="empty"><i>${icon('tasks')}</i><h3>${empty}</h3><p>${current==='home'?'导入上方订单，或选择右侧客服场景开始演练。':'调整筛选条件，或到工作台发起演练。'}</p></div>`;
  return list.map(t=>`<button class="task" data-id="${t.id}"><i class="${t.supplier?'box':'bubble'}">${icon(t.supplier?'box':'chat')}</i>
    <span><b>${label(t)}</b><small>${skillTitle(t)} · ${esc(t.order_id)||pad(t.id)}</small></span>
    <span class="space"></span>${badge(t)}<time>${time(t.created)}</time><span class="chevron">›</span></button>`).join('');
}
function home(){
  const wait=s.pending[0];
  const hasOrder=s.tasks.some(t=>t.order_id==='S-018');
  const manual=s.takeover.includes('G-C');
  return `<section class="hero">
    <small>进货通知演练 &nbsp; / &nbsp; S-018</small>
    <h2>一笔订单，分发到两家工厂</h2>
    <p>核对整件换算和厂家分组，确认后仅生成本地回执。</p>
    <div class="row">${demo('order',(hasOrder?'重放同一订单':'导入演示订单')+icon('arrow'),'primary')}${demo('new','新建一笔演练')}</div>
  </section>${stats()}
  <div class="columns"><section class="card recent"><div class="title"><h2>最近任务</h2><button data-page="tasks" class="link">全部记录 ${icon('arrow')}</button></div>
    ${taskRows(s.tasks.slice(0,6),'还没有演练任务')}</section>
    <section class="card scenes"><div class="title"><h2>客服演练</h2><span class="muted">模拟收件箱</span></div>
      <div class="pane"><h3><em></em>企业微信 <span class="space"></span><button class="link" data-set="takeover">${manual?'解除接管':'人工接管'}</button></h3>
      <p>${manual?'客户群已由人工接管':wait?`等待员工回复 · <b id="clock" data-deadline="${wait.deadline}"></b>`:`客户咨询群 · ${s.timeout} 分钟未回复时补答`}</p>
      <div class="wrap">${demo('customer','客户提问')}${demo('mention','本人 @ 北极星')}${demo('staff','员工已回')}${demo('advance','模拟到期')}${wait?demo('supplement','客户追问'):demo('chatter','普通闲聊')}</div>
      <hr><h3><em class="qn"></em>千牛</h3><p>简单问候生成建议，退款请求转人工。</p>
      <div class="wrap">${demo('greeting','买家问「在吗」')}${demo('refund','申请退款')}</div></div>
    </section>
  </div>`;
}
function listTasks(){
  const list=s.tasks.filter(t=>(!filter||t.status===filter)&&[pad(t.id),t.order_id,t.event,t.trace_id,label(t),skillTitle(t)].join(' ').toLowerCase().includes(query.toLowerCase()));
  $('rows').innerHTML=taskRows(list,'没有匹配的任务');
  $('count').textContent=list.length+' 条';
}
function tasks(){
  return `<section class="card"><div class="title wrap"><input id="search" type="search" placeholder="任务、追踪号或会话" aria-label="搜索任务" value="${esc(query)}">
  <select id="filter" aria-label="状态"><option value="">全部状态</option>${Object.entries(statuses).map(([k,v])=>`<option value="${k}" ${k===filter?'selected':''}>${v}</option>`).join('')}</select>
  <span class="space"></span><span class="muted" id="count"></span></div><div id="rows"></div></section>`;
}
function skills(){
  return `<section class="card channel-controls"><div class="title"><h2>演练策略</h2><span class="chip env">仅模拟收发</span></div>
   <div class="pane wrap"><select id="mode" aria-label="演练策略">${Object.entries({observe:'观察 · 仅预览',assist:'辅助 · 人工确认',auto:'自动 · 仅千牛问候'}).map(([key,n])=>`<option value="${key}" ${s.mode===key?'selected':''}>${n}</option>`).join('')}</select>
   ${setting('mode','应用策略')}<span class="space"></span>${Object.entries({wecom:'企业微信',qianniu:'千牛'}).map(([k,v])=>`<button data-set="${k}" role="switch" aria-checked="${s.channels[k]}" class="switch">${v} · ${s.channels[k]?'已开启':'暂停中'}</button>`).join('')}</div>
   </section><div class="skillList">${s.skills.map(item=>{
    const id=esc(item.id),on=s.enabled[id];
    return `<section class="card"><div class="title"><h2>${esc(item.title)}</h2><button role="switch" aria-checked="${on}" data-enable="${id}" class="switch">${on?'已启用':'已停用'}</button></div>
    <div class="pane"><p>${esc(item.description)}</p><code>${id} · v${esc(item.version)}</code>
    ${id==='group_timeout_reply'&&s.cloud_revision?`<hr>网站托管 · 第 ${s.cloud_revision} 版 · ${s.timeout} 分钟 · ${esc(s.cloud)}`:id==='group_timeout_reply'?`<hr><div class="wrap"><label>新问题等待 <input type="number" id="minutes" min="1" max="120" value="${s.timeout}"> 分钟</label>${setting('timeout','保存')}</div>`:''}
    ${id==='stock_warning'?`<hr><div class="wrap"><input aria-label="汇总时间" type="time" id="at" value="${s.digest.time}"><select aria-label="内部群" id="target">${Object.entries(s.internal).map(([k,v])=>`<option value="${k}" ${k===s.digest.target?'selected':''}>${v}</option>`).join('')}</select>${setting('digest','保存')}${s.previous?setting('rollback','回退'):''}${demo('daily','模拟今日到点')}</div>`:''}
    ${item.handler==='notice'?`<hr><p>${esc(item.notice.template)}</p>${demo('sale','模拟销售单创建')}`:''}
    ${id==='purchase_notify'?`<hr><div class="wrap">${setting('bind',s.bindings.B?'解绑乙厂群':'恢复乙厂群')}${demo('cancel','取消 S-018')}</div>`:''}
    </div></section>`;
  }).join('')}</div>`;
}
function system(){
  const stages={download:"正在验证发布包",verified:"已验签",backup:"正在备份",switching:"切换中",checking:"正在自检",done:"版本切换成功",failed:"未切换，保留原版",reverted:"已恢复原版"};
  const update=s.upgrade?stages[s.upgrade.phase]:"";
  return `<section class="card"><div class="title"><h2>设备与版本</h2><div class="wrap"><button id="download">导出诊断</button><button data-set="backup">备份本机数据</button></div></div>
  <div class="pane facts">${Object.entries({'设备编号':s.station,'构建版本':'v'+s.version+' · '+s.build,'当前身份':s.role==='viewer'?'只读':s.auth?'管理员':'本机操作员','定时器':s.scheduler?'正在运行':'已中断','桌面渠道':'未接入 · 仅模拟','ERP':'虚构订单与库存','最近心跳':time(s.heartbeat),'拟答联调':s.model_ready?'MiMo · 手动测试':'未配置 · 离线演练','任务队列':(s.queue.queued||0)+' 等待 / '+(s.queue.retry||0)+' 重试','知识库':'内外部隔离样本','待查故障':(s.queue.failed||0)+' 条'}).map(([k,v])=>`<div><small>${k}</small>${esc(v)}</div>`).join('')}</div>
    <p class="muted">版本管理 · ${esc(update||"等待管理员发布")}　仅接受已签名的运行包。更新和回退请在网站“桌面智能体”中确认。</p></section>
    <section class="card logs"><div class="title"><h2>故障与权限演练</h2><span class="muted">只使用虚构样例</span></div>
   <div class="pane"><div class="wrap">${demo('fault','模拟库存超时')}${demo('knowledge','外部查包装')}${demo('deny','外部查内部资料')}${s.model_ready?setting('probe','测试一次 MiMo（消耗额度）'):''}
    ${s.paused?setting('reset','备份并重置演练'):''}</div>
    ${s.metrics.length?`<p>上次联调 · ${esc(s.metrics[0].model)} · ${esc(s.metrics[0].outcome)} · ${s.metrics[0].elapsed_ms} ms</p>`:''}
    ${s.jobs.filter(r=>r.error).slice(0,4).map(r=>`<div class="audit"><time>${time(r.created)}</time><code>${esc(r.trace)}</code><span>${esc(r.error)} · ${r.attempts} 次尝试</span></div>`).join('')}</div></section>
   <section class="card logs"><div class="title"><h2>运行记录</h2><span class="muted">最近 50 条</span></div>
   ${s.audit.map(r=>`<div class="audit"><time>${time(r.created)}</time><code>${esc(r.action)}</code><span>${esc(r.detail)}</span></div>`).join('')}</section>`;
}
function showTask(){
  const t=s.tasks.find(x=>x.id===selected);
  if(!t)return;
  $('detail').innerHTML=`<div class="title"><h2>任务 ${pad(t.id)}</h2><button class="link" id="close" aria-label="关闭">${icon('x')}</button></div>
    <div class="pane"><h3>${label(t)} ${badge(t)}</h3>
    <p>${skillTitle(t)} · v${esc(t.version)} · ${new Date(t.created*1000).toLocaleString('zh-CN')}</p>
    <small>触发依据</small><p>${esc(t.reason)}${t.evidence?'<br>'+esc(t.evidence):''}</p>
    <small>消息预览</small><pre>${esc(t.text)||'请人工核实，本次没有拟答。'}</pre>
    <small>来源 &nbsp; ${esc(t.order_id)} ${esc(t.event)}</small>
    ${t.checked?`<p>本地回执已记录于 ${time(t.checked)}，没有真实发送。</p>`:''}
    <div id="traceSteps"></div><div class="row end wrap">
    ${t.trace_id?setting('replay','隔离回放'):''}
    ${t.status==='review'&&t.clicked?'<button data-task="reconcile">核对历史回执</button>':''}${['preview','review'].includes(t.status)?'<button data-task="dismiss">关闭任务</button>':''}
    ${t.status==='preview'?'<button class="primary" data-task="approve">确认模拟发送</button>':''}</div></div>`;
  if(t.trace_id) request('tasks/'+t.id+'/trace').then(data=>{
    if(selected===t.id&&$('traceSteps'))$('traceSteps').innerHTML=`<small>${esc(t.trace_id)} · ${esc(t.source)} ${esc((data.intents||[]).join(' / '))} ${data.writeback?'· 已生成模拟回写':''}</small>`+
      data.steps.map(r=>`<div><time>${time(r.stamp)}</time> ${esc(r.phase)} · ${esc(r.detail)}</div>`).join('');
  }).catch(()=>notify('追踪记录暂不可用'));
  if(!$('detail').open)$('detail').showModal();
  permissions();
}

function permissions(){
  document.querySelectorAll('[data-demo],[data-set],[data-enable],[data-task]').forEach(b=>{
    b.disabled=s.role==='viewer'||(s.mode==='observe'&&b.dataset.task==='approve')||(s.paused&&('demo' in b.dataset||b.dataset.task==='approve'));
  });
}
function clock(){
  if($('clock')){
    const n=Math.max(0,Number($('clock').dataset.deadline)-Math.floor(Date.now()/1000));
    $('clock').textContent=Math.floor(n/60)+' 分 '+n%60+' 秒';
  }
}
function render(){
  $('heading').textContent=pages[current];
  $('station').innerHTML=`${icon('desktop')}<div>本机 · ${esc(s.station)}<small>v${s.version} · ${esc(s.build)}</small></div>`;
  $('nav').innerHTML=Object.entries(pages).map(([key,label])=>`<button data-page="${key}" class="${key===current?'active':''}">${icon(key)}${label}</button>`).join('');
  $('health').textContent=s.paused?'已暂停':s.scheduler?'服务在线':'计时异常';
  $('health').className=s.paused||!s.scheduler?'warning':'';
  $('pause').innerHTML=s.local_pause?icon('play')+'恢复演练':icon('pause')+'暂停演练';
  $('page').innerHTML=(s.paused?`<p class="banner">${s.cloud_pause?"网站已暂停，请由网站管理员恢复。":""}${s.local_pause?"本机暂停中。":""}恢复后不会补发旧任务。</p>`:'')+({home,tasks,skills,system}[current])();
  if(current==='tasks'){
    listTasks();
    $('search').oninput=e=>{query=e.target.value;listTasks()};
    $('filter').onchange=e=>{filter=e.target.value;listTasks()};
  }
  if($('detail').open)showTask();
  permissions();
  clock();
}
async function refresh(force=false){
  if(!force&&(busy||$('auth').open||['INPUT','SELECT'].includes(document.activeElement.tagName)))return;
  try{
    const next=await request('state');
    delete next.now;
    if(s&&current!=='system')s.heartbeat=next.heartbeat;
    if(force||JSON.stringify(next)!==JSON.stringify(s)||$('health').textContent==='连接中断'){
      s=next;
      render();
    }
    if($('auth').open)$('auth').close();
  }catch(e){
    $('health').textContent='连接中断';$('health').className='warning';
    if(force)notify(e.message);
  }
}
$('login').onsubmit=e=>{e.preventDefault();token=$('token').value;$('token').value='';refresh(true)};
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b||busy||!s)return;
  const d=b.dataset;
  if(b.id==='close')return $('detail').close();
  if(d.page||'filter' in d){current=d.page||'tasks';filter=d.filter||'';query='';render();window.scrollTo(0,0);return}
  if(d.id){selected=Number(d.id);return showTask()}
  busy=true;
  try{
    if(b.id==='download'){
      const data=await request('diagnostic');
      const link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
      link.download='polaris-diagnostic.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);return;
    }
    let path,body={};
    if(d.demo)path='demo/'+d.demo;
    if(d.task)path='tasks/'+selected+'/'+d.task;
    if(d.enable){path='settings/enable';body={skill:d.enable,active:!s.enabled[d.enable]}}
    if(d.set){
      path=d.set==='backup'?'backup':'settings/'+d.set;
      switch(d.set){
        case 'wecom':
        case 'qianniu':path='settings/channel';body={channel:d.set,active:!s.channels[d.set]};break;
        case 'mode':path='settings/mode';body.mode=$('mode').value;break;
        case 'replay':path='replay/'+selected;break;
        case 'probe':path='probe';break;
        case 'reset':
          if(!confirm('将备份并清空本机演练任务和记录，保留技能与设备设置。确定继续？'))return;
          path='reset';body.station=s.station;break;
        case 'bind':body.active=!s.bindings.B;break;
        case 'pause':body.active=!s.local_pause;break;
        case 'takeover':body.active=!s.takeover.includes('G-C');break;
        case 'timeout':body.minutes=Number($('minutes').value);break;
        case 'digest':body={at:$('at').value,target:$('target').value};break;
      }
    }
    if(!path)return;
    const result=await request(path,body);
    if(d.task||d.set==='replay')$('detail').close();
    notify(result.message);
  }catch(error){notify(error.message)}
  finally{busy=false;await refresh(true)}
});
refresh(true);setInterval(()=>refresh(),3000);setInterval(clock,1000);
