"""Office A companion. Uses the existing local SSH configuration and pinned B host key."""
import sys,json,threading,time,queue,os
from pathlib import Path
import night151
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'local'/'deployment'))
import station_a as transport

PREFIX=night151.PREFIX
ACTIONS={'status':'probes.py status','reload':'probes.py reload','replay':'replay15.py --json'}
CERTIFY=r"""
import subprocess as sp,sys,json,re
failed=[]
tests=0
frames=0
for name in ('test_integrated','test_adaptive','test_recovery','test_continuity','test_groups',
             'test_advice','test_rehearsal','test_accuracy','test_v15','test_bench151','replay15',
             'verify_preview','verify_continuity','verify_groups','verify_advice'):
    try:
        r=sp.run([sys.executable,'-I','-B','-X','utf8',name+'.py'],capture_output=True,timeout=75)
        if r.returncode:failed.append(name);continue
        if name.startswith('test_'):tests+=int(re.search(rb'Ran (\d+) tests?',r.stderr)[1])
        elif name=='replay15':
            cases=json.loads(r.stdout)
            if cases['failed'] or cases['passed']<30:failed.append(name)
        else:frames+=1
    except Exception:failed.append(name)
print(json.dumps(dict(tests=tests,ocr=frames,passed=locals().get('cases',{}).get('passed',0),failed=failed)))
"""
STOCK=['—','有可用库存','可用量为零','待核实','款号缺失','选款不唯一','仅商品资料','未查库存','数量可满足','可用量不足','单位不符']
JUDGE=['暂无问题','等待人工','群内提及','无人接待超时','人工已接手','待复核','待回群','转人工']
WARNING={'stale':'超过一分钟无心跳','locked':'锁屏停读','title':'未确认测试群','layout':'布局待确认',
         'window':'未找到唯一企微窗口','blocked':'已暂停或接管','preview':'预演服务异常','gap':'画面衔接中断',
         'failed':'本轮曾有识别异常','details':'等待详情刷新','size':'窗口过小','expired':'本轮观察已到时',
         'closed':'桌面已关闭','paused':'观察已暂停','error':'采集异常','storage':'档案异常','blind':'画面不明'}
def execute(key):
    if key=='full':
        return json.loads(transport.ssh(PREFIX+'-',CERTIFY.encode(),timeout=300))
    raw=transport.ssh(PREFIX+ACTIONS[key],timeout=150 if key=='replay' else 18)
    return json.loads(raw)
def label(words,i):
    return words[i] if type(i) is int and 0<=i<len(words) else '—'
def reason(e):
    if e['tailHold']:return '气泡或款号需核对'
    if e['pReady']:return ('结合上文 · ' if e['pContext'] else '')+label(STOCK,e['pStock'])
    if e['pState']==1:return '正在查询'
    if e['pState']==3:return '请求异常'
    if e['pState']==4:return '转人工复核'
    if e['pState']==5:return '结果已过期'
    return {3:'提及边界不清',4:'员工昵称待核',5:'记录未接上'}.get(e['reviewWhy'],label(JUDGE,e['judge']))

def panel():
    import tkinter as tk
    from tkinter import ttk,messagebox
    root=tk.Tk()
    root.title('北极星   /   B 工位远程调试中心  v0.25.1')
    root.geometry('1140x736')
    root.minsize(900,650)
    base='#eff4f6'
    teal='#006e69'
    ink='#163847'
    font='Microsoft YaHei UI'
    root.configure(bg=base)
    top=tk.Frame(root,bg=ink,padx=20,pady=13)
    top.pack(fill='x')
    tk.Label(top,text='北极星   /   远程调试中心   v0.25.1',fg='white',bg=ink,font=(font,15,'bold')).pack(side='left')
    def open_notices():
        import subprocess
        exe=Path(__file__).resolve().parents[2]/"build"/"Polaris.exe"
        try:
            subprocess.Popen([str(exe),"--purchase"],cwd=exe.parent)
        except OSError:
            messagebox.showerror("通知中心","未找到北极星桌面程序，请核对安装目录。",parent=root)
    tk.Button(top,text="通知中心",bg="#e6f5f2",fg=teal,relief="flat",font=(font,10,"bold"),
              padx=10,pady=5,command=open_notices).pack(side="right",padx=6)
    def auto_window():
        import lab19
        if getattr(root,'lab19',None) and root.lab19.winfo_exists():
            root.lab19.lift()
        else:
            root.lab19=lab19.window(root)
    tk.Button(top,text='三群任务与回执',bg='#b54a2b',fg='white',relief='flat',font=(font,10,'bold'),
              padx=11,pady=5,command=auto_window).pack(side='right',padx=6)
    def preview_window():
        import lab18
        if getattr(root,'lab18',None) and root.lab18.winfo_exists():
            root.lab18.lift()
        else:
            root.lab18=lab18.window(root)
    tk.Button(top,text='客服流程 0.18',bg=teal,fg='white',relief='flat',font=(font,10,'bold'),
              padx=12,pady=5,command=preview_window).pack(side='right',padx=6)
    def integrated_window():
        import lab17
        if getattr(root,'lab17',None) and root.lab17.winfo_exists():
            root.lab17.lift()
        else:
            root.lab17=lab17.window(root)
    tk.Button(top,text='收发联调 0.17',bg=teal,fg='white',relief='flat',font=(font,10,'bold'),
              padx=12,pady=5,command=integrated_window).pack(side='right',padx=6)
    def lab_window():
        import lab16
        if getattr(root,'lab',None) and root.lab.winfo_exists():
            root.lab.lift()
        else:
            root.lab=lab16.window(root)
    tk.Button(top,text='0.16 测试记录',bg=teal,fg='white',relief='flat',font=(font,10,'bold'),
              padx=13,pady=5,command=lab_window).pack(side='right')
    def knowledge_window():
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
        from desktop.lab21.center import open_center
        open_center(root)
    tk.Button(top,text='网站知识库',bg='#e6f5f2',fg=teal,relief='flat',font=(font,10,'bold'),
              padx=11,pady=5,command=knowledge_window).pack(side='right',padx=6)
    body=tk.Frame(root,bg=base,padx=20,pady=12)
    body.pack(fill='both',expand=True)
    bar=tk.Frame(body,bg=base)
    bar.pack(fill='x')
    state=tk.StringVar(value='正在连接 B…')
    tk.Label(bar,textvariable=state,bg=base,fg=teal,font=(font,12,'bold')).pack(side='left')
    notice=tk.StringVar()
    info=tk.StringVar()
    result=tk.StringVar(value='离线回放仅使用模拟数据，不操作企微。')
    for var,color in [(info,ink),(notice,'#9a5405')]:
        tk.Label(body,textvariable=var,bg=base,fg=color,font=(font,10),anchor='w').pack(fill='x',pady=2)
    bench=tk.Frame(body,bg='#dcefeb',padx=10,pady=7)
    bench.pack(fill='x',pady=(3,6))
    progress=tk.StringVar(value='内部测试　·　尚未运行')
    bench_detail=tk.StringVar()
    line=tk.Frame(bench,bg='#dcefeb')
    line.pack(side='left',fill='x',expand=True)
    tk.Label(line,textvariable=progress,bg='#dcefeb',fg=teal,font=(font,10,'bold'),anchor='w').pack(fill='x')
    tk.Label(line,textvariable=bench_detail,bg='#dcefeb',fg=ink,font=(font,9),anchor='w').pack(fill='x')
    controls={}
    def show_suite():
        s=night151.status()
        running=bool(s.get('running') and time.time()-s['updated']<125)
        controls['stop'].configure(state='normal' if s.get('running') else 'disabled')
        controls['report'].configure(state='normal' if (night151.HOME/'report.html').exists() else 'disabled')
        for action in ('night','replay'):
            controls[action].configure(state='disabled' if running or active.intersection({'full','replay'}) else 'normal')
        if not s:
            bench_detail.set('300 条规则 + 200 个合成气泡　·　不操作企微')
            return
        b,h=s['bench'],s['health']
        progress.set(f"{s['phase']}　{b['n']}/500　通过 {b['passed']}　待核对 {b['n']-b['passed']}")
        detail_text=f"更新 {s['now'][11:]}　在线采样 {h['online']}/{h['samples']}"
        if s['budget']:
            detail_text+=f"　抽测 {len(s['models'])}/{s['budget']}"
        if s['errors']:
            detail_text+=f"　异常 {len(s['errors'])}"
        bench_detail.set(detail_text)
    def suite(action):
        try:
            if action=='report':
                os.startfile(str(night151.HOME/'report.html'))
                return
            if action=='stop':
                if night151.stop():
                    result.set('已请求停止测试，当前批次结束后收尾。B 的观察将继续。')
                return
            if action=='night' and not messagebox.askokcancel('夜间内部测试',
                    '在 B 回放 500 条模拟消息，每 18 分钟抽测 ERP 和 MiMo，最多 24 次。'
                    '不会向群聊发消息。A 会临时保持唤醒，关闭调试窗口后任务继续。',parent=root):
                return
            if not night151.start(action):
                result.set('已有测试在运行，不能重复启动。')
                return
            result.set('正在启动独立测试进程。关闭此窗口不影响测试。')
            root.after(1800,show_suite)
        except OSError:
            result.set('无法启动测试或打开报告，请检查 A 的本地目录。')
    for name,action in [('查看报告','report'),('停止测试','stop'),('夜间测试','night'),('回放 500 条','replay')]:
        b=tk.Button(bench,text=name,relief='flat',bg='white',fg=teal,font=(font,10),padx=8,pady=4,
                    command=lambda a=action:suite(a))
        b.pack(side='right',padx=(6,0))
        controls[action]=b
    detail=tk.Text(body,wrap='word',font=(font,10),fg=ink,height=10,padx=14,pady=9,
                   bg='white',relief='flat',state='disabled')
    detail.pack(fill='x',pady=(3,10))
    detail.tag_config('heading',foreground=teal,font=(font,10,'bold'))
    style=ttk.Style()
    style.configure('Treeview',rowheight=27,font=(font,9))
    cols=('时间','群','识别','新增','判断与依据','来源','耗时')
    view=ttk.Treeview(body,columns=cols,show='headings',height=8)
    for k,width in zip(cols,(90,70,70,70,265,86,85)):
        view.heading(k,text=k)
        view.column(k,width=width,anchor='center',minwidth=50)
    view.pack(fill='both',expand=True)
    tk.Label(body,textvariable=result,bg=base,fg=teal,anchor='w',font=(font,10)).pack(fill='x',pady=(8,0))
    def render(x):
        state.set(('观察中' if x['live'] else '未在观察')+'    ·    '+str(x['age'])+' 秒前更新')
        info.set('识别 %d 轮     新增 %d     断档 %d     失败 %d     内存 %d MB     热重载 %d 次     详情共享 %s'%
                 (x['loops'],x['added'],x['gaps'],x['failed'],x['rss'],x['reloads'],'开' if x['share'] else '关'))
        notice.set('  /  '.join(WARNING.get(a,a) for a in x['alerts']) or '状态正常    ·    每 5 秒刷新，时间按本轮观察累计')
        detail.config(state='normal')
        detail.delete('1.0','end')
        for row in x['suggestions']:
            detail.insert('end','测试群 %d   ·   %s    %s    %s\n'%(row['group'],row['actor'],row['sku'],label(STOCK,row['stock'])),'heading')
            detail.insert('end',row['question']+'\n'+(row['draft'] or '本条暂无建议')+'\n')
        if not x['suggestions']:detail.insert('end','等待测试群问题。仅显示 B 授权共享的近期记录。')
        detail.config(state='disabled')
        view.delete(*view.get_children())
        for e in reversed(x['events']):
            view.insert('','end',values=('%02d:%02d'%divmod(e['t'],60),e['g'],e['count'],e['fresh'],reason(e),
                label(['—','MiMo','复核话术','备用'],e['pSource']),('%d ms'%e['pWait']) if e['pWait'] else '—'))
    q=queue.Queue()
    active=set()
    def start(action):
        if action in ('replay','full','reload'):
            s=night151.status()
            if s.get('running') and time.time()-s['updated']<125:
                result.set('内部测试中，结束后可运行自检、短回放和重载。')
                return
        if action in active or (action!='status' and active.intersection({'reload','replay','full'})):return
        active.add(action)
        if action!='status':result.set({'replay':'正在 B 运行离线回放…','full':'正在 B 运行读取器、对话及 OCR 测试，约需 1 分钟…','reload':'正在请求安全重载…'}[action])
        def run():
            try:q.put((action,execute(action)))
            except Exception:q.put((action,None))
        threading.Thread(target=run,daemon=True).start()
    def receive():
        while not q.empty():
            key,val=q.get()
            active.discard(key)
            if val is None:
                if key=='status':
                    state.set('连接失败，等待重试')
                    detail.config(state='normal');detail.delete('1.0','end');detail.config(state='disabled')
                    view.delete(*view.get_children())
                    info.set('');notice.set('未收到 B 的当前状态')
                else:result.set('操作失败，请检查 B 的版本与连接。')
            elif key=='status':render(val)
            elif key=='reload':result.set('已提交，等当前观察空闲后重载。请核对热重载次数。' if val['accepted'] else 'B 未在观察或当前不允许重载。')
            elif key=='full':result.set('读取器 %d 项  ·  对话回放 %d 组  ·  OCR %d 组  ·  %s'%(val['tests'],val['passed'],val['ocr'],'失败 '+', '.join(val['failed']) if val['failed'] else '全部通过'))
            else:result.set('回放通过 %d / %d    ·    %s'%(val['passed'],val['total'],'失败项 '+str(val['failed']) if val['failed'] else '全部符合预期'))
        root.after(250,receive)
    for name,action in [('重载读取器','reload'),('完整自检','full'),('离线回放','replay'),('刷新','status')]:
        tk.Button(bar,text=name,font=(font,10),relief='flat',fg='white',bg=teal,padx=13,pady=4,
                 command=lambda a=action:start(a)).pack(side='right',padx=(6,0))
    def refresh():
        show_suite()
        start('status')
        root.after(5000,refresh)
    if '--ui-check' in sys.argv:
        root.withdraw()
        if '--offline' in sys.argv:
            def offline_read(*args, **kwargs):
                raise OSError("offline UI check")
            transport.ssh=offline_read
        lab_window()
        root.lab.withdraw()
        preview_window()
        root.lab18.withdraw()
        auto_window()
        root.lab19.withdraw()
        show_suite()
        if '--offline' in sys.argv:
            render(dict(live=False,age=0,loops=0,added=0,gaps=0,failed=0,rss=0,reloads=0,
                        share=False,alerts=['closed'],suggestions=[],events=[]))
        else:
            render(execute('status'))
        root.update_idletasks()
        root.destroy()
        print('UI OK')
        return
    refresh()
    receive()
    root.mainloop()

if __name__=='__main__':
    if len(sys.argv)==1 or '--ui-check' in sys.argv:panel()
    elif sys.argv[1] in ('night','bench','bench-status','bench-stop'):
        key=sys.argv[1]
        if key=='bench-status':data=night151.status()
        elif key=='bench-stop':data=dict(stopping=night151.stop())
        else:data=dict(started=night151.start('night' if key=='night' else 'replay'))
        print(json.dumps(data,ensure_ascii=False))
    else:
        data=execute(sys.argv[1])
        if sys.argv[1]=='status' and '--detail' not in sys.argv:data.pop('suggestions',None)
        print(json.dumps(data,ensure_ascii=False))
