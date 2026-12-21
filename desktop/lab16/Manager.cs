using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;

sealed class Lab16 : Form {
    [DllImport("user32.dll")]static extern bool RegisterHotKey(IntPtr h,int id,uint mods,uint key);
    [DllImport("user32.dll")]static extern bool UnregisterHotKey(IntPtr h,int id);
    [DllImport("user32.dll")]static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")]static extern IntPtr GetForegroundWindow();
    IntPtr pinned;
    bool idleWait;
    readonly Stopwatch quiet=new Stopwatch();
    [DllImport("kernel32.dll")]static extern uint SetThreadExecutionState(uint state);
    readonly CheckBox permit=new CheckBox();
    readonly Label status=new Label(),count=new Label();
#if LAB17
    readonly TextBox preview=new TextBox{Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical};
#endif
    readonly Timer timer=new Timer{Interval=500};
    readonly string session=Guid.NewGuid().ToString("N");
    readonly string lease=Path.Combine(Lab.Run,"armed"), drain=Path.Combine(Lab.Run,"drain");
    readonly Stopwatch uptime=Stopwatch.StartNew();
    readonly Stopwatch armTime=new Stopwatch(),age=new Stopwatch(),change=new Stopwatch();
    string seen="",last="",reason="",mode="batch",phase="idle",version,prior,requested="";

    uint tick;
    int restarts,rollbacks,stall,updates,beats;
    bool armed,arming,blocked,testing;
    Process child,soak;
    Progress16 state;
    static string Version(string name){
        string f=Path.Combine(Lab.Control,name+".txt");
        if(!File.Exists(f))return null;
        string id=File.ReadAllText(f).Trim();
        if(!Regex.IsMatch(id,"^[a-f0-9]{64}$"))return null;
        string path=CorePath(id);
        return File.Exists(path)&&Lab.Digest(path)==id?id:null;
    }
    static string CorePath(string id){return Path.Combine(Lab.Root,"versions",id+".exe");}
    static bool TestCore(string id){
        if(id==null||Lab.Digest(CorePath(id))!=id)return false;
#if LAB22
        if(!File.Exists(Path.Combine(Lab.Root,"versions",id,"flow22.py")))return false;
#endif
        var p=Lab.Launch(CorePath(id),"--self-test");
        try{return p.WaitForExit(5000)&&p.ExitCode==0;}
        finally{Lab.Terminate(p);}
    }
    void Report(){
        Lab.Put("health.json",new{v=Lab.Version,at=Lab.Now,session,armed,mode,phase,reason,version,prior,
            idleWait,foreground=pinned!=IntPtr.Zero&&GetForegroundWindow()==pinned,
            newInput=Lab.Tick()!=tick,pid=Lab.ProcessId,worker=child==null?0:child.Id,bench=soak==null?0:soak.Id,
            uptime=uptime.ElapsedMilliseconds/1000,age=age.ElapsedMilliseconds/1000,
            restarts,rollbacks,stall,updates,seen,requested,testing,mem=Process.GetCurrentProcess().WorkingSet64/1048576});
    }
    void Event(string kind){
        Lab.Log("manager",new{at=Lab.Now,kind,phase,mode,reason,version,session});
    }
    void StopWork(string why){
        armed=arming=idleWait=false;blocked=true;phase="stopped";reason=why;
        if(File.Exists(lease))File.Delete(lease);
        if(File.Exists(drain))File.Delete(drain);
        Lab.Terminate(child);child=null;Lab.Terminate(soak);soak=null;
#if LAB17
        preview.Clear();
#endif
#if LAB22
        if(why.Contains("F10"))foreach(Control c in Controls)
            if(c is CheckBox && c.Text.StartsWith("登录 Windows"))((CheckBox)c).Checked=false;
#endif
        permit.Checked=false;permit.Enabled=true;
        SetThreadExecutionState(0x80000000);
        status.Text="已停止 · "+why+"。重新勾选并按 F7 才能继续。";
        Event("stop");Report();
    }
    void PauseInput(){
        if(File.Exists(lease))File.Delete(lease);
        if(child!=null&&!child.HasExited)child.WaitForExit(450);
        Lab.Terminate(child);child=null;
        Lab.Terminate(soak);soak=null;
#if LAB17
        preview.Clear();
#endif
        idleWait=true;tick=Lab.Tick();quiet.Restart();
        reason="输入活动，等待原企微窗口空闲 15 秒";phase="waiting-input";
        status.Text=reason+"。F10 可彻底停止。";Event("input");Report();
    }
    bool Waiting(){
        if(!idleWait)return false;
        uint now=Lab.Tick();
        if(now!=tick||GetForegroundWindow()!=pinned){
            quiet.Restart();tick=now;
        }
        if(quiet.Elapsed.TotalSeconds<15){
            if(++beats%4==0)Report();
            return true;
        }
        idleWait=false;
        if(blocked||requested=="hold"){
            blocked=true;requested="";
            phase="blocked";reason="等待继续";Report();return true;
        }
        if(requested=="reload"||requested=="rollback"){Reload(requested=="rollback");requested="";}
        File.WriteAllText(lease,session);
        StartCore();
        if(mode=="passive"&&!idleWait)StartSoak();
        return true;
    }
    void StartCore(){
        if(!armed||child!=null)return;
#if LAB18
        tick=Lab.Tick();
#else
        if(Lab.Tick()!=tick){PauseInput();return;}
#endif
        if(!File.Exists(lease)||version==null||Lab.Digest(CorePath(version))!=version)throw new IOException("version");
        if(File.Exists(drain))File.Delete(drain);
        child=Lab.Launch(CorePath(version),mode+" "+Lab.ProcessId+" "+tick);
        age.Restart();change.Restart();last="";
        blocked=false;phase="running";reason="";
        status.Text="正在运行，保持企业微信在前台。F10 停止。";
        Event("launch");
    }
    void StartSoak(){
        if(!armed||soak!=null)return;
        string py=Path.Combine(Lab.Root,@"..\AutoIM\runtime\python.exe");
        var si=new ProcessStartInfo(py,"-I -B -X utf8 \""+Path.Combine(Lab.Root,"soak.py")+"\" "+Lab.ProcessId){
            WorkingDirectory=Path.Combine(Lab.Root,@"..\AutoIM\Reader15"),CreateNoWindow=true,UseShellExecute=false,
            WindowStyle=ProcessWindowStyle.Hidden};
        soak=Process.Start(si);
        soak.PriorityClass=ProcessPriorityClass.BelowNormal;
        Event("soak");
    }
    void Reload(bool undo){
        string candidate=undo?prior:Version("candidate");
        if(!TestCore(candidate)){
            reason="更新包无效，保留已验证版本";rollbacks++;Event("bad-version");return;
        }
        if(candidate!=version){
            string old=version;version=candidate;prior=old;testing=!undo;
            if(undo)rollbacks++;
            File.WriteAllText(Path.Combine(Lab.Run,"working.txt"),version);
        }
        updates++;
        Event(undo?"rollback":"reload");
    }
    void Control(){
        var cmd=Lab.Get<Request>(Path.Combine(Lab.Control,"request.json"));
        if(cmd==null||cmd.session!=session||String.IsNullOrEmpty(cmd.id)||cmd.id==seen)return;
        seen=cmd.id;
        if(cmd.op=="stop"){StopWork("调试中心停止");return;}
        if(!armed)return;
        if(idleWait){
            if(cmd.op=="hold"){blocked=true;requested="hold";}
            if(cmd.op=="resume"){blocked=false;requested="";quiet.Restart();}
            if(cmd.op=="reload"||cmd.op=="rollback")Reload(cmd.op=="rollback");
            return;
        }
        if(cmd.op=="hold"||cmd.op=="reload"||cmd.op=="rollback"){
            requested=cmd.op;
            if(child!=null){File.WriteAllText(drain,cmd.op);return;}
            if(cmd.op!="hold")Reload(cmd.op=="rollback");
            requested="";return;
        }
        if(cmd.op=="resume"&&child==null&&blocked){
#if LAB18
            tick=Lab.Tick();
#else
            if(Lab.Tick()!=tick||GetForegroundWindow()!=pinned){
                blocked=false;requested="";PauseInput();return;
            }
#endif
            File.WriteAllText(lease,session);requested="";StartCore();
            if(mode=="passive"&&!idleWait)StartSoak();
        }
    }
    void Reap(bool timeout){
        var current=state!=null&&state.pid==child.Id?state:null;
        bool crashed=timeout||child.ExitCode!=0;
        Lab.Terminate(child);child=null;
        if(!armed)return;
        if(timeout)stall++;
        if(crashed){
            reason=timeout?"worker_timeout":"worker_exit";
            if(testing){Reload(true);testing=false;}
            if(++restarts<=2){
                Event("restart");StartCore();return;
            }
        }else if(current!=null&&current.phase=="drained"){
            var op=requested;requested="";
            if(op=="reload"||op=="rollback"){
                Reload(op=="rollback");StartCore();return;
            }
            reason="已在安全位置暂停";
        }else if(current!=null&&current.phase=="complete"&&current.verified==30&&current.dry==500&&!current.pending){
            mode="passive";
            StartSoak();StartCore();return;
        }else{
            reason=current==null?"worker_missing":current.phase+" "+current.issue;
            if(testing){Reload(true);testing=false;}
        }
        Lab.Terminate(soak);soak=null;
#if LAB17
        preview.Clear();
#endif
        phase="blocked";blocked=true;requested="";
        status.Text="已暂停操作 · "+reason+"。保留进度，F10 停止。";
        Event("paused");
    }
    void Pulse(){
        Control();
        if(arming&&armTime.ElapsedMilliseconds>=1100){
            arming=false;
            if(!permit.Checked)return;
            tick=Lab.Tick();pinned=GetForegroundWindow();idleWait=false;blocked=false;
            File.WriteAllText(lease,session);
            SetThreadExecutionState(0x80000003);
            armed=true;permit.Enabled=false;requested="";
#if LAB17
            mode="integration";
#else
            var plan=new BatchPlan(Lab.Ledger);
            mode=plan.Step<30?"batch":Lab.Dry<100?"dry":"passive";
#endif
            StartCore();
            if(mode=="passive")StartSoak();
        }
#if LAB22
        if(armed&&File.Exists(Path.Combine(Lab.Control,"stop-notices")))
#elif LAB17
        if(armed&&armTime.Elapsed.TotalHours>8)
#else
        if(armed&&armTime.Elapsed.TotalHours>110)
#endif
        {StopWork("测试时限已到");return;}
        if(Waiting())return;
#if LAB18
        // The preview-only worker suspends navigation on input without tearing down OCR.
        tick=Lab.Tick();
#else
        if(armed&&!blocked&&Lab.Tick()!=tick){
            if(mode=="passive"&&GetForegroundWindow()==pinned)tick=Lab.Tick();
            else {PauseInput();return;}
        }
#endif
        if(child!=null){
            var v=Lab.Get<Progress16>(Path.Combine(Lab.Run,"progress.json"));
            if(v!=null&&v.pid==child.Id&&v.at!=last){
                last=v.at;state=v;change.Restart();
#if LAB19
#if LAB22
                count.Text=String.Format("通知值班　巡检 {0} 次　F10 停止",v.dry);
#else
                count.Text=String.Format("自动回复　巡检 {0} 次　F10 停止",v.dry);
#endif
#elif LAB18
                count.Text=String.Format("只读联调　巡检 {0} 次　发信关闭",v.dry);
#elif LAB17
                count.Text=String.Format("已核对  {0} / 9      读群  {1} 次",v.verified,v.dry);
#else
                count.Text=String.Format("实发核对  {0} / 30     实机演练  {1} / 500",v.verified,v.dry);
#endif
#if LAB17
                status.Text=v.hint;
#if LAB19
#if LAB22
                preview.Text="仅网站通知与下班固定一句。不会自动对话。";
#else
                preview.Text=String.IsNullOrEmpty(v.preview)?"本群暂无回复正文。发送结果见上方状态和调试中心。":Lab.View(v.preview);
#endif
#else
                preview.Text=Lab.View(v.preview);
#endif
#else
                status.Text=(mode=="passive"?"稳定性测试 · 只读":"执行中 · "+v.phase)+
                    (v.target==0?"":"   "+BatchPlan.Name(v.target))+"\r\n按 F10 停止。保持 B 空闲。";
#endif
                if(v.phase=="listening"||v.phase=="verified"||v.phase=="dry-ok"||v.phase=="passive-ok")testing=false;
            }
            if(child.HasExited)Reap(false);
            else if(change.Elapsed.TotalSeconds>48)Reap(true);
        }
        if(soak!=null&&soak.HasExited){
            var exit=soak.ExitCode;
            soak.Dispose();soak=null;
            if(exit==0){StopWork("稳定性测试完成");return;}
            reason="稳定性测试中断 "+exit;Event("soak-exit");
            if(++restarts<=2)StartSoak();
            else {StopWork("稳定性检查未通过");return;}
        }
        if(++beats%4==0){
            Report();
            if(beats%60==0){
                var folder=new DirectoryInfo(Lab.Run);
                foreach(var f in folder.GetFiles("issue-*.bin"))
                    if(f.LastWriteTimeUtc<DateTime.UtcNow.AddDays(-3))f.Delete();
                Lab.Log("heartbeat",new{at=Lab.Now,phase,armed,mode,
                    worker=child==null?0:child.Id,mb=child==null||child.HasExited?0:child.WorkingSet64/1048576,
                    verified=state==null?0:state.verified,dry=state==null?0:state.dry});
            }
        }
    }

    protected override void WndProc(ref Message m){
        if(m.Msg==0x312){
            if(m.WParam.ToInt32()==10)StopWork("F10");
            else if(permit.Checked&&!arming&&!armed){
                arming=true;armTime.Restart();restarts=0;
                status.Text="松开 F7。测试启动后请保持 B 空闲。";
            }
            return;
        }
        base.WndProc(ref m);
    }
    Lab16(){
#if LAB19
#if LAB22
        Text="北极星  ·  通知和值班  v0.25.1";
#else
        Text="北极星  ·  三群自动回复  v0.19.0";
#endif
#elif LAB18
        Text="北极星  ·  客服预演  v0.18.0";
#elif LAB17
        Text="北极星  ·  收发联调  v0.17.1";
#else
        Text="北极星  ·  B 自动化测试中心  v0.16.1  ·  断点复核";
#endif
        version=Version("active");
        prior=version;
        if(!TestCore(version))throw new IOException();
#if !LAB18
        var plan=new BatchPlan(Lab.Ledger);
#endif
#if !LAB17
        int group=plan.Step==30?BatchPlan.Previous(30+Lab.Dry%6):
            (plan.Pending?BatchPlan.Target(plan.Step):BatchPlan.Previous(plan.Step));
        bool draft=Lab.LegacyDraft(plan);
        if(draft)group=BatchPlan.Target(plan.Step);
#endif
        BackColor=Color.White;Font=new Font("Microsoft YaHei UI",10);
        StartPosition=FormStartPosition.Manual;Location=new Point(12,40);TopMost=true;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        ClientSize=new Size(474,357);
#if LAB19
#if LAB22
        count.Text="通知中心 · 三个测试群";
#else
        count.Text="三个测试群 · 自动回复";
#endif
#elif LAB18
        count.Text="客服预演　只读 · 不发消息";
#elif LAB17
        count.Text="已核对  "+plan.Step+" / 9      三群轮询";
#else
        count.Text=String.Format("实发核对  {0} / 30     实机演练  {1} / 500",plan.Step,Lab.Dry*5);
#endif
        count.Font=new Font(Font.FontFamily,13,FontStyle.Bold);
        count.ForeColor=Color.Teal;count.Bounds=new Rectangle(16,16,446,33);Controls.Add(count);
#if LAB22
        Controls.Add(new Label{Text="进货限三个测试群，新客户群自动纳入值班。\r\n仅下班固定一句，规则和开关见网站值班管理。\r\nF10 停止。锁屏时等待，空闲后尝试恢复企微。",
            BackColor=Color.FromArgb(226,245,243),Padding=new Padding(10),Bounds=new Rectangle(17,54,440,87)});
        string runKey=@"Software\Microsoft\Windows\CurrentVersion\Run";
        const string startup="PolarisPurchase22";
        var boot=new CheckBox{Text="登录 Windows 后启动通知和值班（F10 关闭自启）",Bounds=new Rectangle(19,150,445,42)};
        using(var k=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(runKey))boot.Checked=k!=null&&(k.GetValue(startup) as string)=="\""+Application.ExecutablePath+"\"";
        boot.CheckedChanged+=delegate{
           try{using(var k=Microsoft.Win32.Registry.CurrentUser.CreateSubKey(runKey)){
              if(boot.Checked)k.SetValue(startup,"\""+Application.ExecutablePath+"\"");
              else k.DeleteValue(startup,false);
           }}catch{status.Text="未能更改登录自启，请检查权限。";}
        };
        Controls.Add(boot);
        permit.Text="已开启通知，停止后勾选并按 F7 恢复";
#elif LAB19
        Controls.Add(new Label{Text="仅北极星测试群、北极星测试群2、北极星测试群3\r\n新提问 @ 北极星或等待 5 分钟触发，自动发送。\r\n人工接手取消，正文通过核对才发送，间隔至少 30 秒。",
            BackColor=Color.FromArgb(226,245,243),Padding=new Padding(10),Bounds=new Rectangle(17,54,440,87)});
        Controls.Add(new Label{Text="保持企微前台，三个群名可见，草稿为空。\r\n切群会标为已读。输入时暂停切换和发送。\r\nF10 立即停止，运行 8 小时后自动结束。",Bounds=new Rectangle(17,151,443,72)});
        permit.Text="已开启本轮自动回复　·　停止后勾选并按 F7 重启";
#elif LAB18
        Controls.Add(new Label{Text="仅北极星测试群、群2、群3 · 轮询会标为已读\r\n库存询问由 ERP 核对，MiMo 生成建议\r\n人工接手撤销建议，全程不输入、不发送",
            BackColor=Color.FromArgb(226,245,243),Padding=new Padding(10),Bounds=new Rectangle(17,54,440,87)});
        Controls.Add(new Label{Text="勾选后，点企微任一测试群空输入框并按 F7。\r\n操作时暂停切群，空闲后核对并补读。\r\nF10 停止，最长运行 8 小时。",Bounds=new Rectangle(17,151,443,72)});
        permit.Text="确认三个测试群，允许只读轮询、补读和空闲更新";
#elif LAB17
        Controls.Add(new Label{Text="仅北极星测试群、群2、群3，每群 3 条\r\n北极星发送测试38–46，核对后至少等 30 秒\r\n按群监听，MiMo 只预演，模型内容不会发送",
            BackColor=Color.FromArgb(226,245,243),Padding=new Padding(10),Bounds=new Rectangle(17,54,440,87)});
        Controls.Add(new Label{Text="保持三个完整群名可见，关闭旧轮询。\r\n勾选后点任一测试群空输入框，按 F7。\r\n发完后轮询检查，8 小时自动停止。",Bounds=new Rectangle(17,151,443,72)});
        permit.Text="已核实北极星账号、三个群名、固定实发和空闲更新";
#else
        Controls.Add(new Label{Text="北极星发送测试08–37　·　每群十条\r\n二群 → 三群 → 一群　·　列表与搜索交替\r\n本机核对后至少间隔 30 秒，异常不重发。",
            BackColor=Color.FromArgb(226,245,243),Padding=new Padding(10),Bounds=new Rectangle(17,54,440,87)});
        Controls.Add(new Label{Text=(draft?"仅复核上次暂停的固定草稿，请勿手动发出。":"关闭轮询，群名完整可见，保持企微前台和空白草稿。")+"\r\n勾选后点击「"+BatchPlan.Name(group)+"」输入框，按 F7。\r\n完成后自动执行不发送的演练和稳定性测试。",Bounds=new Rectangle(17,151,443,72)});
        permit.Text="确认北极星账号和三个测试群，允许本轮联调及空闲更新";
#endif
        permit.Bounds=new Rectangle(17,222,450,39);Controls.Add(permit);
        status.Bounds=new Rectangle(17,276,440,73);status.ForeColor=Color.Teal;Controls.Add(status);
        status.Text="未启动。请勿在测试期间操作 B。F10 随时停止。";
#if LAB17
        ClientSize=new Size(474,474);
        preview.Bounds=new Rectangle(17,350,440,108);
#if LAB22
        preview.Text="等待网站通知和值班任务。";
#else
        preview.Text="当前没有建议。只显示本机预演，绝不自动发送。";
#endif
        Controls.Add(preview);
#endif
        Shown+=delegate{
            if(!RegisterHotKey(Handle,7,0x4000,0x76)||!RegisterHotKey(Handle,10,0x4000,0x79)){
                permit.Enabled=false;status.Text="F7 或 F10 已被占用，请关闭旧测试窗口后重新打开。";return;
            }
#if LAB19
            permit.Checked=true;
            arming=true;armTime.Restart();
#if LAB22
            status.Text="等待企微前台，按网站规则执行。";
#else
            status.Text="等待企微前台，建立三群基线后自动回复。";
#endif
#if LAB22
            preview.Text="等候进货或网站值班任务。";
#else
            preview.Text="只处理启动后确认的新问题。";
#endif
#endif
            Report();timer.Start();
        };
        timer.Tick+=delegate{
            try{Pulse();}
            catch(Exception e){
                try{StopWork("检查失败 "+e.GetType().Name);}catch{Close();}
            }
        };
        FormClosing+=delegate{
            timer.Stop();
            UnregisterHotKey(Handle,7);UnregisterHotKey(Handle,10);
            try{StopWork("已关闭");}catch{Lab.Terminate(child);Lab.Terminate(soak);}
        };
    }
    [STAThread]static int Main(string[] args){
        if(args.Length==1&&args[0]=="--self-test"){
#if LAB18
            return TestCore(Version("active"))?0:11;
#else
            return TestCore(Version("active"))?BatchPlan.Test():11;
#endif
        }
        if(args.Length!=0||!Lab.Site)return 2;
        bool first;
        using(var m=new System.Threading.Mutex(true,@"Local\PolarisLab16",out first)){
            if(!first)return 3;
            SetProcessDPIAware();Application.EnableVisualStyles();
            try{Application.Run(new Lab16());return 0;}
            catch(Exception e){MessageBox.Show("启动检查未通过 "+e.GetType().Name,"北极星");return 5;}
        }
    }
}
