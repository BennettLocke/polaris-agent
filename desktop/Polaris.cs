using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.Net;
using System.Text;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using System.Collections.Generic;
using Data = System.Collections.Generic.Dictionary<string,object>;
[assembly:System.Reflection.AssemblyVersion("0.25.1.0")]
[assembly:System.Reflection.AssemblyProduct("北极星桌面智能体")]

class Station : Form {
 const string admin="https://ai.513sjbz.com/admin/polaris";
 const string runkey=@"Software\Microsoft\Windows\CurrentVersion\Run";
 const string taskName="Polaris-Station-B";
 static string home=AppDomain.CurrentDomain.BaseDirectory;
 static Color ink=Color.FromArgb(24,51,65), teal=Color.FromArgb(7,109,100);
 static EventWaitHandle show;
 static Mutex instance;
 readonly NotifyIcon tray=new NotifyIcon();
 readonly System.Windows.Forms.Timer clock=new System.Windows.Forms.Timer();
 Label service,site,local,info,detail,desktop,wait,notice;
 Button pause,take,pair,start;
 readonly Watch reader;
 readonly Panel dashboard=new Panel{Dock=DockStyle.Fill};
 Label readerStatus;
 bool cloudPause;
 bool ReaderAllowed(){
    return ready&&!PurchaseDesk.ManagerOpen()&&!localPause&&!manual&&!cloudPause&&!locked&&!quitting&&(DateTime.Now-lastOK).TotalSeconds<18;
 }
 void ShowReader(){dashboard.Hide();reader.Show();reader.BringToFront();}
 PurchaseDesk purchase;
 void OpenPurchase(){
    if(purchase==null||purchase.IsDisposed){
        purchase=new PurchaseDesk(()=>reader.Block()){Icon=Icon};
        purchase.Show();
    }else{purchase.WindowState=FormWindowState.Normal;purchase.Activate();}
 }
 void OpenReader(){
    BringUp();
    if(PurchaseDesk.ManagerOpen()){
        MessageBox.Show("进货任务窗口已打开。先关掉该窗口再启动只读观察，以免两个程序同时切群。","北极星");return;
    }
    ShowReader();
 }
 TextBox code;
 bool ready,busy,localPause,manual,quitting,locked,shown,attempted;
 DateTime lastOK=DateTime.MinValue;
 [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
 static Data Call(string action,object value){
    string key=File.ReadAllText(Path.Combine(home,"desktop.key")).Trim();
    if(key.Length!=48)throw new Exception();
    var json=new JavaScriptSerializer();
    using(var c=new LocalClient()){
        c.Proxy=null;
        c.Encoding=Encoding.UTF8;
        c.Headers["Authorization"]="Bearer "+key;
        c.Headers["X-Polaris"]="1";
        c.Headers["Content-Type"]="application/json";
        var body=json.Serialize(new {action=action,value=value});
        return json.Deserialize<Data>(c.UploadString("http://127.0.0.1:8716/api/desktop","POST",body));
    }
 }
 sealed class LocalClient:WebClient{
    protected override WebRequest GetWebRequest(Uri uri){
        var req=(HttpWebRequest)base.GetWebRequest(uri);
        req.AllowAutoRedirect=false; req.Timeout=9500; req.ReadWriteTimeout=9500;
        return req;
    }
 }
 static bool StartWorker(){
    try{
        dynamic svc=Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service"));
        svc.Connect(); dynamic task=svc.GetFolder(@"\").GetTask(taskName);
        if(task.State!=4)task.Run(null);
        return true;
    }catch{return false;}
 }
 static Icon Star(){
    using(var bmp=new Bitmap(32,32))using(var g=Graphics.FromImage(bmp)){
        g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        g.Clear(teal);
        g.FillPolygon(Brushes.White,new Point[]{new Point(16,1),new Point(19,13),new Point(30,16),new Point(19,19),new Point(16,31),new Point(13,19),new Point(2,16),new Point(13,13)});
        return Icon.FromHandle(bmp.GetHicon());
    }
 }
 Label L(Control root,string s,int x,int y,int w,int h,float pt,bool bold=false){
    var l=new Label{Text=s,Location=new Point(x,y),Size=new Size(w,h),BackColor=Color.Transparent,
        ForeColor=ink,TextAlign=ContentAlignment.MiddleLeft,Font=new Font("Microsoft YaHei UI",pt,bold?FontStyle.Bold:FontStyle.Regular)};
    root.Controls.Add(l);return l;
 }
 Panel Card(int top,int height){
    var c=new Panel{Location=new Point(20,top),Size=new Size(500,height),BackColor=Color.White};
    Controls.Add(c);return c;
 }
 Button B(Control root,string text,int x,int y,int w,Action click,bool primary=false){
    var b=new Button{Text=text,Location=new Point(x,y),Size=new Size(w,35),FlatStyle=FlatStyle.Flat,
        ForeColor=primary?Color.White:teal,BackColor=primary?teal:Color.FromArgb(229,243,241),
        Cursor=Cursors.Hand};
    b.FlatAppearance.BorderSize=0;
    b.Click+=(s,e)=>click();root.Controls.Add(b);return b;
 }
 void OpenSite(){Process.Start(new ProcessStartInfo(admin){UseShellExecute=true});}
 void BringUp(){Show();WindowState=FormWindowState.Normal;Activate();}
 void Shortcut(){
    string path=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"北极星.lnk");
    if(File.Exists(path))return;
    dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
    dynamic shortcut=shell.CreateShortcut(path);
    shortcut.TargetPath=Application.ExecutablePath;
    shortcut.WorkingDirectory=home;
    shortcut.Description="北极星桌面智能体";shortcut.Save();
 }
 void OnSession(object sender,SessionSwitchEventArgs e){
    if(e.Reason==SessionSwitchReason.SessionLock || e.Reason==SessionSwitchReason.RemoteDisconnect)locked=true;
    else if(e.Reason==SessionSwitchReason.SessionUnlock || e.Reason==SessionSwitchReason.RemoteConnect)locked=false;
    if(IsHandleCreated)BeginInvoke(new Action(()=>{if(locked)reader.Block();Ping();}));
 }
 void Ping(){Send("ping",locked?"locked":"online");}
 void BeginStart(){
    attempted=true;
    notice.Text=StartWorker()?"已申请启动，等待后台响应…":"无法启动任务，请让 B 管理员完成一次启动授权。";
 }
 async void Send(string action,object value){
    if(busy||quitting)return;
    if((action=="pause"||action=="takeover")&&value is bool&&(bool)value)reader.Block();
    busy=true;
    try{
        var r=await Task.Run(()=>Call(action,value));
        if(quitting)return;
        lastOK=DateTime.Now;
        if(action=="pair")code.Text="";
        if(action!="ping")notice.Text=action=="pair"?"配对已提交，等待网站同步。":"操作已生效。";
        else if(!ready)notice.Text="关闭窗口会缩到托盘，退出应用后后台继续计时。";
        ready=true;
        DrawState(r);
    }catch(WebException ex){
        if(ex.Response!=null){
            using(var res=(HttpWebResponse)ex.Response){
                notice.Text=res.StatusCode==HttpStatusCode.Conflict?"操作被拒绝，请核对配对码或现有绑定。":"本机认证失败，请联系维护人员。";
            }
        }else{
            ready=false;service.Text="任务服务未连接";service.ForeColor=Color.Firebrick;
            site.Text="网站状态未知";wait.Text="等待后台连接";desktop.Text="尚未确认桌面状态";
            if(!attempted)BeginStart();
        }
    }catch{ready=false;notice.Text="无法读取本机站点配置，请使用原安装目录中的程序。";}
    finally{
        busy=false;
        if(!ReaderAllowed())reader.Block();
        start.Visible=!ready;
        pause.Enabled=take.Enabled=pair.Enabled=ready;
    }
 }
 void DrawState(Data r){
    localPause=(bool)r["local_pause"];manual=(bool)r["takeover"];
    bool cloud=(bool)r["cloud_pause"];
    cloudPause=cloud;
    service.Text=(bool)r["paused"]?"已暂停 · "+(localPause?(cloud?"本机和网站":"本机"):"网站"):"任务服务在线";
    service.ForeColor=(bool)r["paused"]?Color.DarkOrange:teal;
    site.Text="网站 · "+r["sync"];
    local.Text="站点  "+r["station"]+"    /    v"+r["version"];
    desktop.Text=locked?"桌面已锁定":"桌面可用";
    info.Text="无人接待 "+r["minutes"]+" 分钟   ·   规则第 "+r["applied"]+" 版";
    reader.SetRuleMinutes(Convert.ToInt32(r["minutes"]));
    long stamp=Convert.ToInt64(r["last"]);
    detail.Text="最近同步  "+(stamp==0?"尚无记录":DateTimeOffset.FromUnixTimeSeconds(stamp).LocalDateTime.ToString("MM-dd HH:mm:ss"))+"     ·     预览 "+r["previews"]+" 条";
    long due=Convert.ToInt64(r["deadline"]);
    wait.Text=due==0?"当前没有等待中的问题":"等待至 "+DateTimeOffset.FromUnixTimeSeconds(due).LocalDateTime.ToString("HH:mm:ss")+"   ·   第 "+r["wait_revision"]+" 版";
    pause.Text=localPause?"解除本机暂停":"本机暂停";
    take.Text=manual?"结束人工接管":"接管模拟群";
    tray.Text="北极星 · "+service.Text;
 }
 public Station(bool check){
    SuspendLayout();
    Text="北极星 · 桌面智能体"; Icon=Star(); BackColor=Color.FromArgb(241,246,247);
    Font=new Font("Microsoft YaHei UI",9.5f);
    AutoScaleDimensions=new SizeF(96,96); AutoScaleMode=AutoScaleMode.Dpi;
    ClientSize=new Size(540,628); FormBorderStyle=FormBorderStyle.FixedSingle;
    StartPosition=FormStartPosition.Manual; Location=new Point(6,18); MaximizeBox=false;
    L(this,"北极星",20,9,110,46,19,true);
    L(this,"桌面端 v0.25.1",130,13,135,40,10,true).ForeColor=teal;
    local=L(this,"正在连接本机…",273,11,255,42,9);
    var c=Card(65,118);
    service=L(c,"正在检测",16,7,277,38,13,true);
    site=L(c,"网站 · 检查中",292,7,196,38,10,true);
    desktop=L(c,"桌面状态",16,46,200,26,10);
    L(c,"客服仅预演 · 进货限三个测试群，结果限内部群",16,76,476,30,9);
    start=B(c,"启动后台",358,46,125,BeginStart);
    var r=Card(194,149);
    info=L(r,"等待规则同步",16,5,468,33,11,true);
    detail=L(r,"",16,39,465,26,9);wait=L(r,"",16,65,465,26,9);
    pause=B(r,"本机暂停",16,100,141,()=>Send("pause",!localPause),true);
    take=B(r,"接管模拟群",166,100,141,()=>Send("takeover",!manual));
    B(r,"网站设置  ↗",316,100,166,OpenSite);
    var p=Card(354,73);
    L(p,"设备配对",16,16,87,40,10,true);
    code=new TextBox{Location=new Point(112,22),Width=235,MaxLength=16,UseSystemPasswordChar=true};
    p.Controls.Add(code);
    pair=B(p,"提交配对码",357,17,125,()=>Send("pair",code.Text));
    var reading=Card(438,79);
    L(reading,"企业微信",16,6,141,29,11,true);
    readerStatus=L(reading,"未运行",16,39,152,29,9);
    B(reading,"打开只读观察",169,22,145,OpenReader);
    B(reading,"通知中心",323,22,159,OpenPurchase,true);
    reader=new Watch(()=>{reader.Hide();dashboard.Show();},s=>readerStatus.Text=s,ReaderAllowed);
    var autostart=new CheckBox{Text="登录 Windows 后启动",Location=new Point(25,535),AutoSize=true};
    Controls.Add(autostart);
    notice=L(this,"连接过程中请稍候…",24,571,504,46,9);
    B(this,"复制诊断摘要",366,530,154,()=>{
        try{Clipboard.SetText(local.Text+" · "+service.Text+" · "+site.Text+" · "+detail.Text+" · "+desktop.Text);notice.Text="已复制状态摘要，不含凭据。";}catch{notice.Text="剪贴板忙，请重试。";}
    });
    pause.Enabled=take.Enabled=pair.Enabled=false;start.Visible=false;
    dashboard.Controls.AddRange(Controls.Cast<Control>().ToArray());
    Controls.Add(dashboard);Controls.Add(reader);
    ResumeLayout(true);
    if(check)return;
    string cmd="\""+Application.ExecutablePath+"\" --tray";
    using(var k=Registry.CurrentUser.OpenSubKey(runkey)){autostart.Checked=k!=null&&Equals(k.GetValue("PolarisStation"),cmd);}
    autostart.Click+=(s,e)=>{
        try{using(var k=Registry.CurrentUser.CreateSubKey(runkey)){
            if(autostart.Checked) k.SetValue("PolarisStation",cmd);else k.DeleteValue("PolarisStation",false);
        }}catch{autostart.Checked=!autostart.Checked;notice.Text="无法保存启动设置。";}
    };
    var menu=new ContextMenuStrip();
    menu.Items.Add("打开北极星",null,(s,e)=>BringUp());
    menu.Items.Add("通知中心",null,(s,e)=>OpenPurchase());
    menu.Items.Add("企业微信只读",null,(s,e)=>OpenReader());
    menu.Items.Add("停止企业微信观察",null,(s,e)=>reader.Block());
    menu.Items.Add("暂停本机",null,(s,e)=>Send("pause",true));
    menu.Items.Add("网站设置",null,(s,e)=>OpenSite());
    menu.Items.Add("退出桌面应用（后台继续计时）",null,(s,e)=>{quitting=true;Close();});
    tray.ContextMenuStrip=menu;tray.Icon=Icon;tray.Text="北极星 · 模拟演练";tray.Visible=true;
    tray.DoubleClick+=(s,e)=>BringUp();
    SystemEvents.SessionSwitch+=OnSession;
    clock.Interval=1000;clock.Tick+=(s,e)=>{
        if(show.WaitOne(0))BringUp();
        if((DateTime.Now-lastOK).TotalSeconds>=5)Ping();
    };
    Shown+=(s,e)=>{
        if(shown)return;shown=true;
        try{Shortcut();}catch{notice.Text="请手动创建桌面快捷方式。";}
        if(Environment.GetCommandLineArgs().Contains("--tray"))Hide();
        clock.Start();Ping();
    };
    FormClosing+=(s,e)=>{
        if(!quitting && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();return;}
        quitting=true;if(purchase!=null&&!purchase.IsDisposed){purchase.Close();if(!purchase.IsDisposed){quitting=false;e.Cancel=true;return;}}reader.Shutdown();clock.Stop();SystemEvents.SessionSwitch-=OnSession;tray.Visible=false;tray.Dispose();
    };
 }
 [STAThread] static int Main(string[] a){
    SetProcessDPIAware();
    Application.EnableVisualStyles();
    Application.SetCompatibleTextRenderingDefault(false);
    if(a.Contains("--purchase-check"))return PurchaseDesk.Check(a.Contains("--capture"));
    if(a.Contains("--purchase") || (a.Length==0&&!File.Exists(Path.Combine(home,"desktop.key"))&&!File.Exists(Path.Combine(home,"AutoIM","Reader15","integrated.py")))){
        using(var desk=new PurchaseDesk(){Icon=Star()})Application.Run(desk);
        return 0;
    }
    if(a.Contains("--reader-check"))return Watch.OfflineCheck();
    if(a.Contains("--archive-check"))return Watch.ArchiveCheck();
    if(a.Contains("--selfcheck")){
        using(var form=new Station(true)){
            form.DrawState(new Data{{"local_pause",false},{"takeover",false},{"cloud_pause",false},{"paused",false},{"sync","已连接"},{"station","test0001"},{"version","0.4.0"},{"minutes",5},{"applied",1},{"last",0},{"previews",0},{"deadline",0}});
            if(a.Contains("--capture")){
                form.Opacity=0;form.ShowInTaskbar=false;form.Show();Application.DoEvents();
                using(var bmp=new Bitmap(form.Width,form.Height)){form.DrawToBitmap(bmp,new Rectangle(Point.Empty,form.Size));bmp.Save(Path.Combine(home,"check.png"));}
            }
            form.ShowReader();
            if(a.Contains("--desk-check"))return form.reader.DeskCheck(a.Contains("--capture"))?0:4;
            if(a.Contains("--capture")){
                Application.DoEvents();
                using(var bmp=new Bitmap(form.reader.Width,form.reader.Height)){form.reader.DrawToBitmap(bmp,new Rectangle(Point.Empty,form.reader.Size));bmp.Save(Path.Combine(home,"check-reader.png"));}
            }
            return form.dashboard.Controls.Count>=7&&form.reader.Controls.Count>=10&&!form.ReaderAllowed()?0:1;
        }
    }
    if(a.Contains("--verify")){
        try{var r=Call("status",null);return r.ContainsKey("applied")?0:2;}catch{return 3;}
    }
    bool created;
    instance=new Mutex(true,@"Local\PolarisStationDesktop",out created);
    show=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\PolarisStationActivate");
    if(!created){show.Set();return 0;}
    Application.Run(new Station(false));GC.KeepAlive(instance);return 0;
 }
}
