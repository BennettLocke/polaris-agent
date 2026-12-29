using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using System.Threading.Tasks;

sealed class IdleClock {
    long last;
    bool active;
    internal void Touch(long now){last=now;}
    internal bool Due(long now,bool running,bool busy){
        if(!running||busy||!active)Touch(now);
        active=running&&!busy;
        return active&&now-last>=15000;
    }
}

sealed partial class Console28 : IMessageFilter {
    readonly IdleClock idle=new IdleClock();
    readonly Stopwatch elapsed=Stopwatch.StartNew();
    readonly Timer guardTimer=new Timer{Interval=250};
    readonly WindowGuard guard=new WindowGuard();
    TextBox shortcut,url;
    Label layoutStatus;
    int recallId;
    bool checking;
    long nextCheck;
    Package pending;
    internal static bool RegisterRecall(string value,Func<uint,uint,bool> register){
        var parts=value.ToUpperInvariant().Split('+').Select(x=>x.Trim()).ToArray();
        uint mods=0;
        foreach(string name in parts.Take(parts.Length-1)){
            uint flag=name=="CTRL"?2u:name=="ALT"?1u:name=="SHIFT"?4u:name=="WIN"?8u:0u;
            if(flag==0||(mods&flag)!=0)return false;
            mods|=flag;
        }
        string key=parts.Last();
        return mods!=0&&key.Length==1&&key[0]>='A'&&key[0]<='Z'&&register(mods|0x4000,key[0]);
    }
    void BindRecall(bool save){
        int id=recallId==11?12:11;
        if(!RegisterRecall(shortcut.Text,(mods,key)=>RegisterHotKey(Handle,id,mods,key))){
            info.Text="热键格式无效或已占用，保留原设置。可双击托盘召回。";
            tray.ShowBalloonTip(5000,Host.Name,info.Text,ToolTipIcon.Warning);
            return;
        }
        if(recallId!=0)UnregisterHotKey(Handle,recallId);
        recallId=id;
        if(save){
            try{new Slots(Host.Root).Write("recall",shortcut.Text);info.Text="召回热键已保存。";}
            catch{info.Text="热键仅本次生效，写入失败。";}
        }
    }
    public bool PreFilterMessage(ref Message m){
        if((m.Msg>=0x100&&m.Msg<=0x109)||(m.Msg>=0x200&&m.Msg<=0x20e)||(m.Msg>=0xa0&&m.Msg<=0xad)){
            var c=Control.FromChildHandle(m.HWnd);
            if(c==this||c!=null&&Contains(c))idle.Touch(elapsed.ElapsedMilliseconds);
        }
        return false;
    }
    void BringBack(){
        idle.Touch(elapsed.ElapsedMilliseconds);
        WindowState=FormWindowState.Normal;
        var area=Screen.PrimaryScreen.WorkingArea;
        Location=new Point(area.Left+Math.Max(0,(area.Width-Width)/2),area.Top+Math.Max(0,(area.Height-Height)/2));
#if !QA28
        if(trayStart){Opacity=1;ShowInTaskbar=true;}
#endif
        Show();TopMost=true;Activate();TopMost=false;
    }
#if QA28
    internal long RecallCheck(){
        // Exercise the Win32 registration and message path without generating keystrokes.
        string key="Ctrl+Shift+Alt+Z";
        if(!RegisterRecall(key,(mods,k)=>RegisterHotKey(Handle,11,mods,k)))throw new Exception("QA shortcut busy");
        recallId=11;
        try{
            if(RegisterRecall(key,(mods,k)=>RegisterHotKey(Handle,12,mods,k))){
                UnregisterHotKey(Handle,12);
                throw new Exception("Duplicate hotkey");
            }
            var msg=Message.Create(Handle,0x312,new IntPtr(11),IntPtr.Zero);
            var watch=Stopwatch.StartNew();
            WndProc(ref msg);
            if(!Visible||WindowState!=FormWindowState.Normal)throw new Exception("Recall failed");
            return watch.ElapsedMilliseconds;
        }finally{UnregisterHotKey(Handle,11);recallId=0;}
    }
#endif
    void GuardStatus(){
        layoutStatus.Text=guard.paused?"临时解锁，5 分钟无操作后重锁":guard.Status;
    }
    void ControlsCard(Panel log){
        shortcut=new TextBox{Text="Ctrl+Alt+P",Bounds=new Rectangle(25,65,156,30)};
        log.Controls.Add(shortcut);
        ActionAt(log,"保存召回热键",190,59,142,()=>BindRecall(true));
#if !PREVIEW
        ActionAt(log,"锁定当前三窗布局",350,59,185,delegate{
            try{guard.Save();GuardStatus();}
            catch(InvalidDataException ex){Error(ex.Message);}
            catch{Error("无法保存布局，请检查窗口和配置权限。");}
        });
        ActionAt(log,"临时解锁",546,59,115,delegate{
            if(!guard.Active)return;
            try{guard.Pause(elapsed.ElapsedMilliseconds,WindowGuard.Input());GuardStatus();}
            catch{Error("未能读取系统操作时间。");}
        });
        ActionAt(log,"一键平铺三窗并锁定",672,59,210,delegate{
            try{guard.Tile();GuardStatus();}
            catch{Error("未能完成平铺锁定，请检查窗口和配置权限。");}
        },true);
        layoutStatus=TextAt(log,"",375,5,512,50,9,Brand);
        GuardStatus();
#endif
        url=new TextBox{Bounds=new Rectangle(25,118,636,30)};
        log.Controls.Add(url);
        ActionAt(log,"保存 HTTPS 更新源",672,110,210,SaveUrl);
    }
    static string Setting(string name,string initial){
        string path=Path.Combine(Host.Root,name);
        return File.Exists(path)?File.ReadAllText(path).Trim():initial;
    }
    void StartControls(){
        Application.AddMessageFilter(this);
        try{
            shortcut.Text=Setting("recall",shortcut.Text);
            url.Text=Setting("https","");
#if !QA28
            BindRecall(false);
#if !PREVIEW
            guard.Load();GuardStatus();
#endif
#endif
        }catch{info.Text="本机配置读取失败，请重新保存。";}
        guardTimer.Tick+=delegate{
            long now=elapsed.ElapsedMilliseconds;
            if(idle.Due(now,service.Running,!Visible||!Enabled||updates.Visible||service.Stopping||
                transition||migrating||desk.Editing||Control.MouseButtons!=MouseButtons.None||
                (desk.Visible&&desk.ContainsFocus&&desk.ActiveControl is TextBoxBase)))Hide();
#if !PREVIEW
            try{if(!service.Protected){guard.Tick(now);GuardStatus();}}
            catch{layoutStatus.Text="暂时无法检查窗口，将重试";}
#endif
        };
        guardTimer.Start();
        CheckOnline();
    }
    void SaveUrl(){
        if(transition||checking){info.Text="请等待本次检查完成。";return;}
        try{
            string value=url.Text.Trim();
            if(value!="")Feed.Endpoint(value);
            new Slots(Host.Root).Write("https",value);
            pending=null;install.Text="检查更新";nextCheck=0;
            info.Text=value==""?"已关闭 HTTPS 定时检查。":"已启用 HTTPS，所选目录仅在连接失败时使用。";
            CheckOnline();
        }catch{info.Text="无法保存，请填写完整 HTTPS 地址，以 /latest.json 结尾。";}
    }
    async void CheckOnline(){
#if !PREVIEW
        if(service.Protected&&!Visible)return;
#endif
        if(checking||transition||closing||pending!=null||elapsed.ElapsedMilliseconds<nextCheck)return;
        nextCheck=elapsed.ElapsedMilliseconds+30*60*1000;
        checking=true;
        try{
            string endpoint=Setting("https","");
            if(endpoint=="")return;
            string folder=Setting("source","");
            pending=await Task.Run(()=>Feed.Online(new Slots(Host.Root),endpoint,folder));
            if(!IsDisposed&&!closing){
                info.Text="已验证 v"+pending.version+"，点击安装并重启。";
                install.Text="安装并重启";
                tray.ShowBalloonTip(5000,Host.Name,info.Text,ToolTipIcon.Info);
            }
        }catch(InvalidDataException ex){if(!IsDisposed)info.Text=ex.Message;}
        catch{if(!IsDisposed)info.Text="在线检查未通过，保留当前版本。";}
        finally{checking=false;}
    }
    Button install;
}
