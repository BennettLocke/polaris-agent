using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using Timer=System.Windows.Forms.Timer;

sealed partial class Console28 : Form {
    static readonly Color Ink=Color.FromArgb(17,46,61),Brand=Color.FromArgb(0,112,104),
        Slate=Color.FromArgb(79,104,117),Paper=Color.FromArgb(241,246,247),Tint=Color.FromArgb(218,241,237);
    readonly PurchaseDesk desk=new PurchaseDesk();
    readonly Panel canvas=new Panel(),home=new Panel(),updates=new Panel(),knowledge=new Panel(),test=new Panel();
    readonly Timer pulse=new Timer{Interval=1000};
    readonly Service28 service=new Service28();
    readonly Button[] nav=new Button[7];
    readonly string run;
    readonly bool trayStart;
    internal bool WatchStart;
    bool opened;
    protected override bool ShowWithoutActivation {get{return trayStart&&!opened;}}
    EventWaitHandle opener;
    NotifyIcon tray;
    Label current,detail,site,info,history,dry;
    Button task,undo;
    CheckBox startup;
    bool closing,transition,hotkey,migrating;
    const string RunKey=@"Software\Microsoft\Windows\CurrentVersion\Run",StartupName="PolarisDesktop28";
    [DllImport("user32.dll")]static extern bool RegisterHotKey(IntPtr h,int id,uint mods,uint key);
    [DllImport("user32.dll")]static extern bool UnregisterHotKey(IntPtr h,int id);

    static Label TextAt(Control parent,string value,int x,int y,int w,int height,float size,Color color,bool bold=false){
        var l=new Label{Text=value,Bounds=new Rectangle(x,y,w,height),TextAlign=ContentAlignment.MiddleLeft,
            ForeColor=color,Font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular),
            AutoEllipsis=true,UseMnemonic=false};
        parent.Controls.Add(l);return l;
    }
    static Panel Card(Control parent,int x,int y,int w,int h){
        var p=new Panel{BackColor=Color.White,Bounds=new Rectangle(x,y,w,h)};
        parent.Controls.Add(p);return p;
    }
    static Button ActionAt(Control parent,string label,int x,int y,int w,Action action,bool primary=false){
        var b=new Button{Text=label,Bounds=new Rectangle(x,y,w,40),FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,
            BackColor=primary?Brand:Tint,ForeColor=primary?Color.White:Brand,UseVisualStyleBackColor=false};
        b.FlatAppearance.BorderSize=0;b.Click+=delegate{action();};parent.Controls.Add(b);return b;
    }
    internal Console28(string session,bool hide){
        run=session;trayStart=hide;
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Text=Host.Name+"    v"+Build.Number;Font=new Font("Microsoft YaHei UI",10);BackColor=Paper;
        SuspendLayout();AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;StartPosition=FormStartPosition.CenterScreen;
        AutoScroll=true;ClientSize=new Size(1154,676);MinimumSize=new Size(780,540);
        var area=Screen.PrimaryScreen.WorkingArea;

        var rail=Card(this,0,0,176,676);rail.BackColor=Ink;
        TextAt(rail,"✦  北极星",19,17,151,54,17,Color.White,true);
        TextAt(rail,Build.Channel=="stable"?"正式通道":"测试通道   /   离线",24,66,150,24,9,Color.FromArgb(141,218,206));
        string[] labels={"工作台","通知中心","群聊监控","客服值班","知识库","本机演练","设置与更新"};
        int pos=0;
        for(int i=0;i<labels.Length;i++){
            int page=i;
            if(i==2||i==3||i==5&&Build.Channel!="preview")continue;
            var button=ActionAt(rail,labels[i],12,119+pos++*52,152,delegate{Navigate(page);});
            button.TextAlign=ContentAlignment.MiddleLeft;button.Padding=new Padding(12,0,0,0);
            nav[i]=button;
        }
        TextAt(rail,"桌面版  "+Build.Number,24,608,145,32,9,Color.LightSteelBlue);
        canvas.Bounds=new Rectangle(176,0,978,676);Controls.Add(canvas);
        foreach(var panel in new[]{home,updates,knowledge,test}){
            panel.Dock=DockStyle.Fill;canvas.Controls.Add(panel);
        }
        desk.TopLevel=false;desk.FormBorderStyle=FormBorderStyle.None;
        desk.Dock=DockStyle.Fill;canvas.Controls.Add(desk);
        Home();Settings();Library();
#if PREVIEW
        Practice();
#endif
        Navigate(0);
        ResumeLayout(true);
        Size=new Size(Math.Min(Width,area.Width),Math.Min(Height,area.Height));
        if(session!=null){
            MinimumSize=new Size(Math.Min(area.Width,780),Math.Min(area.Height,540));
            // Warm up layout before first recall without flashing or taking focus.
            if(hide){Opacity=0;ShowInTaskbar=false;}
            Shown+=Opened;
            FormClosing+=ClosingApp;
            pulse.Tick+=Tick;
        }
    }
    void Navigate(int page){
        for(int i=0;i<nav.Length;i++){
            if(nav[i]==null)continue;
            nav[i].BackColor=i==page?Brand:Ink;
            nav[i].ForeColor=i==page?Color.White:Color.FromArgb(204,222,227);
        }
        home.Visible=page==0;knowledge.Visible=page==4;test.Visible=page==5;updates.Visible=page==6;
        if(page==1){
            desk.Show();desk.Visit(0);desk.BringToFront();
        }else{
            desk.Hide();
            (page==0?home:page==4?knowledge:page==5?test:updates).BringToFront();
            if(run!=null&&page==6)RefreshHistory();
        }
    }
    void Home(){
        TextAt(home,"工作台",32,21,620,49,20,Ink,true);
        TextAt(home,"通知、群聊和值班共用一个企业微信窗口。",34,73,860,30,11,Slate);
        var top=Card(home,32,127,914,158);
        TextAt(top,"本机执行器",24,14,380,28,10,Slate);
        current=TextAt(top,"",22,44,620,40,17,Brand,true);
        detail=TextAt(top,"",24,86,855,62,10,Slate);
        task=ActionAt(top,"启动通知和值班",700,32,183,Toggle,true);
        var status=Card(home,32,303,914,105);
        TextAt(status,"网站与进货队列",24,11,625,30,10,Slate);
        site=TextAt(status,"",24,43,671,48,11,Ink,true);
        ActionAt(status,"查看通知记录",700,32,183,delegate{Navigate(1);});
        string[] names={"进货管理","群聊与值班","异常处理"};
        string[] captions={"管理厂家绑定和进货模板。","查看群聊、员工和值班时间。","核对未送达的通知。"};
        for(int i=0;i<3;i++){
            int n=i;
            var panel=Card(home,32+i*310,429,294,155);
            TextAt(panel,names[i],18,13,260,35,13,Ink,true);
            TextAt(panel,captions[i],18,50,268,33,10,Slate);
            ActionAt(panel,"查看详情  →",18,95,132,delegate{Navigate(1);desk.Visit(n==0?1:n==1?3:4);});
        }
        TextAt(home,Build.Channel=="preview"?"演练数据独立保存，本版无企业微信操作和业务网站登录功能。":
            "关闭窗口后继续在托盘运行。执行器运行时，按 F10 可紧急停止通知和值班。",33,602,905,48,10,Slate);
        PaintState();
    }
    void PaintState(){
        current.Text=service.Status;detail.Text=service.Detail;site.Text=desk.Connection;
        task.Enabled=service.Available&&!transition&&!service.Stopping&&!migrating;
        task.BackColor=task.Enabled?Brand:Paper;
        task.Text=service.Running?"安全停止":service.Available?"启动通知和值班":"未接管企微";
    }
    void Library(){
        TextAt(knowledge,"知识库",32,24,840,55,20,Ink,true);
        var p=Card(knowledge,32,113,914,210);
        TextAt(p,"北极星知识库",24,21,850,43,15,Ink,true);
        TextAt(p,"由网站统一维护与审核。当前值班只使用固定话术，不向客户发送知识库回答。",24,70,868,44,11,Slate);
#if PREVIEW
        TextAt(p,"测试版已隔离线上知识库。",24,128,860,40,11,Brand);
#else
        ActionAt(p,"打开网站知识库 ↗",24,132,186,delegate{
            try{Process.Start("https://ai.513sjbz.com/admin/polaris#knowledge");}catch{Error("请在浏览器登录网站后台。");}
        },true);
#endif
    }
    void Practice(){
        TextAt(test,"本机演练",32,24,840,55,20,Ink,true);
        var panel=Card(test,32,105,914,451);
        TextAt(panel,"进货通知校验",25,20,820,39,15,Ink,true);
        TextAt(panel,"仅使用本机样例，验证通知格式、群绑定及离线发送保护。",25,70,850,32,11,Slate);
        ActionAt(panel,"运行演练",25,123,164,delegate{
            int code=PurchaseDesk.Check(false);
            dry.Text=code==0?"通过    目标群、供应商与入库记录一致，已拦截错群和离线实发。\r\n\r\n商品：刻度半斤\r\n颜色：红色\r\n进货：3件\r\n备注：送至百鑫\r\n\r\n本次实际发送 0 条。":"演练未通过   "+code;
        },true);
        dry=TextAt(panel,"尚未运行",26,173,850,255,11,Brand);
    }
    void Settings(){
        TextAt(updates,"设置与更新",32,24,840,55,20,Ink,true);
        var p=Card(updates,32,98,914,280);
        TextAt(p,Host.Name+"    v"+Build.Number,24,18,860,38,15,Ink,true);
        TextAt(p,"更新通道     /     "+Build.Channel+"     /     "+Build.Commit.Substring(0,10),24,61,820,30,10,Slate);
        install=ActionAt(p,"检查更新",24,111,150,()=>Upgrade(false,false),true);
        ActionAt(p,"导入签名包",188,111,150,()=>Upgrade(true,false));
        undo=ActionAt(p,"回退上一版",352,111,150,()=>Upgrade(false,true));undo.Enabled=false;
        ActionAt(p,"选择更新目录",516,111,160,ChooseFolder);
        ActionAt(p,"使用 Gitee",690,111,154,delegate{
            if(transition||checking)return;
            try{
                var slots=new Slots(Host.Root);
                slots.Write("source","");slots.Write("https","");
                url.Clear();pending=null;install.Text="检查更新";
                info.Text="已选 Gitee。私有仓库需要本机 Git 已登录。";
            }catch{info.Text="更新源配置保存失败。";}
        });
        info=TextAt(p,"仅确认安装后才切换。可选择局域网目录，或使用本机已登录的 Git 检查更新。",24,170,858,85,11,Slate);
        var log=Card(updates,32,397,914,226);
#if PREVIEW
        TextAt(log,"测试版独立运行，不设置登录自启。",24,14,830,34,11,Brand);
#else
        startup=new CheckBox{Text="登录 Windows 后启动北极星并收进托盘",Bounds=new Rectangle(25,14,345,37)};
        log.Controls.Add(startup);
#endif
        ControlsCard(log);
        history=TextAt(log,"",24,155,862,65,10,Slate);
    }
    void RefreshHistory(bool showSource=true){
        var slots=new Slots(Host.Root);
        if(showSource&&!transition&&pending!=null)info.Text="已验证 v"+pending.version+"，点击安装并重启。";
        else if(showSource&&!transition&&url.Text!="")info.Text="HTTPS 优先，连接失败时尝试已选目录。清空地址并保存可关闭在线检查。";
        else if(showSource&&!transition&&File.Exists(slots.FileAt("source"))){
            string source=File.ReadAllText(slots.FileAt("source"));
            if(source!="")info.Text="当前更新目录  "+source;
        }
        undo.Enabled=slots.state.previous!=""&&!transition;
        string f=slots.FileAt("events.log");
        try{history.Text=File.Exists(f)?String.Join("\r\n",File.ReadLines(f).Reverse().Take(2)):"还没有更新或恢复记录。";}
        catch(IOException){history.Text="运行记录正在写入。";}
    }
    bool Confirm(string message){return MessageBox.Show(this,message,Host.Name,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)==DialogResult.Yes;}
    void Error(string message){MessageBox.Show(this,message,Host.Name,MessageBoxButtons.OK,MessageBoxIcon.Information);}
    void ChooseFolder(){
        if(transition)return;
        using(var picker=new FolderBrowserDialog{Description="选择包含此通道 latest.json 和签名程序的目录",ShowNewFolderButton=false}){
            if(picker.ShowDialog(this)!=DialogResult.OK)return;
            try{
                new Slots(Host.Root).Write("source",picker.SelectedPath);
                info.Text=Setting("https","")==""?"已选择更新目录。点击检查更新读取此目录内的签名包。":"已选择 HTTPS 连接失败时使用的目录。";
            }catch{info.Text="未能保存目录。";}
        }
    }
    void EnableNavigation(bool value){
        // Hidden pages have no button. Updating must work with either menu.
        foreach(var item in nav)if(item!=null)item.Enabled=value;
    }
    async void Upgrade(bool local,bool back){
        if(transition||service.Stopping||migrating)return;
        if(checking){info.Text="后台正在检查更新，请稍候。";return;}
        if(desk.Editing){info.Text="请先完成当前操作并保存修改。";return;}
        transition=true;
        try{
            var slots=new Slots(Host.Root);
            string id=slots.state.previous,dir=null,description="回退至上一个可用版本";
            if(back){
                if(String.IsNullOrEmpty(id))return;
                slots.PathFor(id,Host.StartPath);
            }else{
                if(local){
                    using(var picker=new OpenFileDialog{Filter="签名清单|latest.json",FileName="latest.json"}){
                        if(picker.ShowDialog(this)!=DialogResult.OK)return;
                        dir=Path.GetDirectoryName(picker.FileName);
                    }
                }
                info.Text="正在检查通道、版本和签名…";
                if(!local&&File.Exists(slots.FileAt("source"))){
                    string saved=File.ReadAllText(slots.FileAt("source"));
                    if(saved!="")dir=saved;
                }
                string endpoint=local?"":Setting("https","");
                var p=(!local?pending:null)??await Task.Run(()=>endpoint!=""?Feed.Online(slots,endpoint,dir):
                    dir==null&&Gitee.Installed?Gitee.Download(slots):Feed.Download(slots,dir));
                if(!await Task.Run(()=>Host.StartAndWait(slots.PathFor(p.sha,Host.StartPath),"--self-test",30000)))
                    throw new InvalidDataException("新版预检未通过");
                id=p.sha;description="安装 v"+p.version;
            }
            bool oneClick=!local&&!back&&pending!=null&&id==pending.sha;
            if(!oneClick&&!Confirm(description+" 并重启北极星？将保留本机记录，网站账号需重新登录。")){info.Text="已取消切换。";return;}
            if(desk.Editing){info.Text="有操作尚未完成，暂不更新。";return;}
            if(service.Stopping){info.Text="请等当前操作完成后再更新。";return;}
            Navigate(6);
            EnableNavigation(false);
            info.Text="正在等待执行器安全退出…";
            if(!await service.Drain(false)){info.Text="未确认当前操作结束，继续保留本版。";return;}
            Host.Restart=id;closing=true;Close();
        }catch(InvalidDataException ex){info.Text=ex.Message;}
        catch(Exception){info.Text="无法取得或验证发布包。已保留当前版本，可稍后再试或导入签名包。";}
        finally{
            transition=false;
            if(!IsDisposed&&!Disposing&&!closing){EnableNavigation(true);RefreshHistory(false);}
        }
    }
    void SetBoot(object sender,EventArgs e){
        try{
            using(var k=Registry.CurrentUser.CreateSubKey(RunKey)){
                if(startup.Checked){
                    if(k.GetValue("PolarisPurchase22")!=null)throw new InvalidOperationException();
                    k.SetValue(StartupName,"\""+Host.StartPath+"\" --tray");
                }else k.DeleteValue(StartupName,false);
            }
        }catch{
            startup.CheckedChanged-=SetBoot;startup.Checked=!startup.Checked;startup.CheckedChanged+=SetBoot;
            Error("无法更改自启。请确认旧版登录自启已关闭，并检查权限。");
        }
    }
    async void Exit(){
        if(transition||service.Stopping||migrating)return;
        if(desk.Editing){
            BringBack();
            if(!Confirm("有未保存的修改或未完成的操作。退出会放弃本地修改，已提交的请求请稍后核对。仍要退出吗？"))return;
        }
        transition=true;
        try{
            if(!service.Running||await service.Drain(false)){Watchdog.Stop();closing=true;Close();}
            else Error("当前发送尚未结束，保留程序运行。");
        }catch{Error("退出检查未完成。");}finally{transition=false;}
    }
    void ClosingApp(object sender,FormClosingEventArgs e){
        if(!closing&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();}
    }
    void EnsureStopKey(){
        if(!hotkey)hotkey=RegisterHotKey(Handle,10,0x4000,0x79);
        if(!hotkey)throw new InvalidOperationException("F10 被占用，请先关闭旧版值班窗口。");
    }
    async void Toggle(){
        if(transition||service.Stopping||migrating)return;
        try{
            if(service.Running){await service.Drain(true);return;}
            if(!service.Available||!Confirm("已核对旧版已退出、草稿和历史发送结果。按现有网站规则启动真实通知和值班？"))return;
            EnsureStopKey();service.Start(false);
        }catch(Exception ex){Error(ex is InvalidOperationException?ex.Message:"启动或停止失败，请核对工位环境。");}
        finally{PaintState();}
    }
    protected override void WndProc(ref Message m){
        if(m.Msg==0x312&&recallId!=0&&m.WParam.ToInt32()==recallId){BringBack();return;}
        if(m.Msg==0x312&&m.WParam.ToInt32()==10&&hotkey){
            service.Stop(true);PaintState();return;
        }
        base.WndProc(ref m);
    }
    void Opened(object sender,EventArgs e){
        if(trayStart){
            Hide();
#if !QA28
            // Restore taskbar behavior before registering hotkeys on the final HWND.
            ShowInTaskbar=true;Opacity=1;
#endif
        }
        opened=true;
        opener=EventWaitHandle.OpenExisting(Host.Signal);
        var menu=new ContextMenuStrip();
        menu.Items.Add("打开"+Host.Name,null,delegate{BringBack();});
        menu.Items.Add("设置与更新",null,delegate{BringBack();Navigate(6);});
        menu.Items.Add("退出应用",null,delegate{Exit();});
        tray=new NotifyIcon{Icon=Icon,Text=Host.Name,Visible=true,ContextMenuStrip=menu};
        tray.DoubleClick+=delegate{BringBack();};
        if(startup!=null){
            using(var k=Registry.CurrentUser.OpenSubKey(RunKey))startup.Checked=k!=null&&
                (k.GetValue(StartupName) as string)=="\""+Host.StartPath+"\" --tray";
            startup.CheckedChanged+=SetBoot;
        }
#if !PREVIEW && !QA28
        if(service.Available){
            service.CheckProtection(WatchStart);
            StationStart();
        }
#endif
        if(service.Resume&&!migrating){
            try{EnsureStopKey();service.Start(true);}
            catch(Exception ex){new Slots(Host.Root).Log(ex is InvalidOperationException?ex.Message:"执行器未恢复，请核实工位环境");}
        }
        PaintState();pulse.Start();Host.Ready(run);StartControls();
    }
    string lastAlarm="";
    void Tick(object sender,EventArgs e){
        if(opener.WaitOne(0))BringBack();
#if !PREVIEW && !QA28
        if(service.Available)StationTick();
#endif
        service.Pulse();PaintState();CheckOnline();
        var warning=service.Alarm;
        if(!String.IsNullOrEmpty(warning)&&lastAlarm!=warning&&tray!=null)
            tray.ShowBalloonTip(10000,"北极星 · 工位提醒",warning,ToolTipIcon.Warning);
        lastAlarm=warning;
        if(!service.Running&&hotkey){UnregisterHotKey(Handle,10);hotkey=false;}
    }
    protected override void Dispose(bool disposing){
        if(disposing&&!IsDisposed){
            pulse.Dispose();guardTimer.Dispose();
            Application.RemoveMessageFilter(this);
            if(recallId!=0)UnregisterHotKey(Handle,recallId);
            if(hotkey){UnregisterHotKey(Handle,10);hotkey=false;}
            if(tray!=null){tray.Visible=false;tray.Dispose();}
            if(opener!=null)opener.Dispose();
            service.Dispose();desk.DisposeDesk();
        }
        base.Dispose(disposing);
    }
    internal static int Check(bool capture){
        using(var ui=new Console28(null,false)){
            ui.Opacity=0;ui.ShowInTaskbar=false;ui.Show();
            if(ui.desk.PageCount!=5||!ui.desk.SafeExample||ui.service.Running)return 35;
            for(int page=0;page<7;page++){
                if(ui.nav[page]==null)continue;
                ui.Navigate(page);
                Application.DoEvents();
#if !PREVIEW
                if(page==6){
                    var card=ui.layoutStatus.Parent;
                    int edge=0;
                    foreach(string label in new[]{"锁定当前三窗布局","临时解锁","一键平铺三窗并锁定"}){
                        var button=card.Controls.OfType<Button>().SingleOrDefault(b=>b.Text==label);
                        if(button==null||!button.Visible||button.Left<edge||!card.ClientRectangle.Contains(button.Bounds))return 40;
                        edge=button.Right;
                    }
                }
#endif
                if(capture)using(var image=new Bitmap(ui.Width,ui.Height)){
                    ui.DrawToBitmap(image,new Rectangle(Point.Empty,ui.Size));
                    image.Save(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"desktop-"+page+".png"));
                }
            }
            ui.EnableNavigation(false);
            if(ui.nav.Any(item=>item!=null&&item.Enabled))return 37;
            ui.EnableNavigation(true);
            if(ui.nav.Any(item=>item!=null&&!item.Enabled))return 39;
            if(ui.service.Running||!ui.desk.SafeExample)return 36;
            ui.Hide();
        }
        return 0;
    }
}
