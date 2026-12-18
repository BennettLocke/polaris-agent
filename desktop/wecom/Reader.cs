using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;
[assembly:System.Reflection.AssemblyVersion("0.6.0.2")]
[assembly:System.Reflection.AssemblyProduct("北极星 · 企业微信只读观察")]

sealed class Reader:Form {
 [DllImport("user32.dll")]static extern bool SetProcessDPIAware();
 static readonly string Folder=AppDomain.CurrentDomain.BaseDirectory;
 static readonly string StateFile=Path.Combine(Folder,"wecom-status.json");
 static readonly string Settings=Path.Combine(Folder,"wecom-layout.json");
 static readonly Color Teal=Color.FromArgb(7,109,100);
 readonly JavaScriptSerializer json=new JavaScriptSerializer();
 readonly Watch watch=new Watch();
 readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
 readonly Label status=new Label(),stats=new Label(),tip=new Label();
 readonly TextBox preview=new TextBox();
 readonly Button stop=new Button();
 bool enabled=true,locked,busy,closing;
 int epoch,count,session,attempts,seen;
 string lastSettings="";
 class Frame {
    public string state="window",config="";
    public Probe p=new Probe();
    public WeWindow w;
    public int windows;
    public string[] rows=new string[0];
 }
 static Frame Read(){
    var f=new Frame();
    try{
        if(!WeWindow.Unlocked()){f.state="locked";return f;}
        var windows=WeWindow.All();
        f.windows=windows.Count;
        if(f.windows==0)return f;
        f.w=windows[0];
        if(windows.Count>1){f.state="multiple";return f;}
        var w=f.w;
        var t=new Tuning();
        if(File.Exists(Settings)){
            f.config=File.ReadAllText(Settings);
            t=new JavaScriptSerializer().Deserialize<Tuning>(f.config);
            if(t.scale<1||t.scale>3)throw new InvalidDataException();
        }
        using(var b=w.Paint(t.mode)){
            if(b==null){f.state="render";return f;}
            f.rows=f.p.Read(b,Math.Max(1,w.Dpi/96.0),t);
            f.state=f.p.State;
        }
        if(!w.Same()){f.rows=new string[0];f.state="window";}
    }catch(Exception ex){f.state="error-"+ex.GetType().Name;}
    return f;
 }
 void Report(string state,Frame f){
    try{
        var w=f.w;var p=f.p;
        var data=new {v=3,time=DateTimeOffset.UtcNow.ToUnixTimeSeconds(),state,
          samples=attempts,windows=f.windows,width=w==null?0:w.W,height=w==null?0:w.H,
          dpi=w==null?0:w.Dpi,kind=w==null?"":w.Class,version=w==null?"":w.Version,
          headers=p.Headers,title=p.Verified,x=p.Left,y=p.TitleY,top=p.Top,bottom=p.Bottom,divider=p.Split,
          bounds=p.HeaderBounds,prefix=p.Prefix,testLines=p.TestLines,right=p.Right,boxes=p.Boxes,
          lines=p.Lines,bound=watch.Bound,confirmed=seen,added=count,session};
        // This pre-created file contains numeric diagnostics only. No screen, group or body.
        if(File.Exists(StateFile))File.WriteAllText(StateFile,json.Serialize(data),new UTF8Encoding(false));
    }catch(IOException){}catch(UnauthorizedAccessException){}
 }
 void Clear(){
    watch.Clear();preview.Clear();count=0;seen=0;
    stats.Text="仅显示本机可见文字，不保存聊天记录";
 }
 void Change(string reason){
    epoch++;Clear();status.Text=reason;Report(closing?"closed":locked?"locked":"paused",new Frame());
 }
 async void Tick(){
    if(busy||!enabled||closing||locked)return;
    busy=true;
    int ticket=epoch;
    try{
        var f=await Task.Run(()=>Read());
        if(closing||ticket!=epoch||locked||!enabled)return;
        attempts++;
        if(lastSettings!=f.config){Clear();lastSettings=f.config;}
        bool was=watch.Bound;
        var added=watch.Sample(f.w==null?0:f.w.Handle.ToInt64(),f.state=="matched",f.rows);
        if(was&&!watch.Bound)Clear();
        if(watch.Bound){
            if(!was)session++;
            count+=added.Count;
            foreach(string text in watch.Visible){
                int n=Guard.Test(text);if(n>0 && n<=9)seen|=1<<(n-1);
            }
            status.Text="只读观察中   ·   "+Guard.Group;
            string current=String.Join(Environment.NewLine,watch.Visible.Select((s,i)=>
                (watch.Visible.SequenceEqual(f.rows)?Pretty(f.p.Labels[i])+"   ":"")+Pretty(s)));
            if(preview.Text!=current){preview.Text=current;preview.SelectionStart=preview.TextLength;preview.ScrollToCaret();}
            stats.Text=String.Format("已确认 {0} 条    新增 {1} 条    {2:HH:mm:ss}",watch.Visible.Length,count,DateTime.Now);
        }else{
            preview.Clear();
            switch(f.state){
             case "window":status.Text="请打开企业微信，保持聊天窗口可见";break;
             case "multiple":status.Text="请只保留一个企业微信主窗口";break;
             case "locked":status.Text="桌面已锁定，观察暂停";break;
             case "title":status.Text="未确认测试群，停止读取";break;
             case "matched":status.Text="核对「北极星只读测试01」中…";break;
             case "divider":status.Text="未确认消息区下边界，停止读取";break;
             case "blank":status.Text="未读到标题，请保持企业微信可见";break;
             default:status.Text="等待可识别的企业微信聊天窗口";break;
            }
            stats.Text="未绑定 · 不读取其他会话    "+DateTime.Now.ToString("HH:mm:ss");
        }
        Report(f.state,f);
    }finally{busy=false;}
 }
 void Session(object sender,SessionSwitchEventArgs e){
    if(!IsHandleCreated||closing)return;
    BeginInvoke(new Action(()=>{
        if(e.Reason==SessionSwitchReason.SessionLock||e.Reason==SessionSwitchReason.RemoteDisconnect){locked=true;Change("锁屏或断开，观察暂停");}
        if(e.Reason==SessionSwitchReason.SessionUnlock||e.Reason==SessionSwitchReason.RemoteConnect){locked=false;if(enabled)Tick();}
    }));
 }
 void Place(Control c,int x,int y,int w,int h,string text){
    c.SetBounds(x,y,w,h);c.Text=text;Controls.Add(c);
 }
 static string Pretty(string s){
    return System.Text.RegularExpressions.Regex.Replace(s,@"(?<=[一-鿿]) +| +(?=[一-鿿])","");
 }
 Reader(){
    Font=new Font("Microsoft YaHei UI",10);
    BackColor=Color.FromArgb(244,248,248);ForeColor=Color.FromArgb(24,51,65);
    Text="北极星 · 企业微信只读观察  0.6 预览版";AutoScaleMode=AutoScaleMode.Dpi;
    ClientSize=new Size(478,444);FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
    Place(status,18,16,446,34,"正在核对测试群…");status.ForeColor=Teal;status.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
    Place(stats,18,52,440,26,"首屏只作基线");stats.ForeColor=Color.DimGray;
    Place(preview,18,84,442,218,"");
    preview.Multiline=true;preview.Height=218;preview.ReadOnly=true;preview.BackColor=Color.White;
    preview.ScrollBars=ScrollBars.Vertical;preview.ShortcutsEnabled=false;preview.TabStop=false;
    Place(tip,18,316,445,61,"仅观察「北极星测试群」可见文字，可能包含昵称和时间。\\r\\n切换会话会清空预览。不会点击、输入、回复或上传正文。".Replace("\\r\\n",Environment.NewLine));
    Place(stop,18,387,210,39,"暂停并清空");stop.BackColor=Teal;stop.ForeColor=Color.White;stop.FlatStyle=FlatStyle.Flat;
    stop.Click+=(s,e)=>{enabled=!enabled;stop.Text=enabled?"暂停并清空":"重新开始";Change(enabled?"正在重新核对…":"已暂停并清空");if(enabled)Tick();};
    var quit=new Button();Place(quit,244,387,216,39,"退出只读观察");quit.Click+=(s,e)=>Close();
    timer.Interval=2400;timer.Tick+=(s,e)=>Tick();
    Shown+=(s,e)=>{SystemEvents.SessionSwitch+=Session;timer.Start();Tick();};
    FormClosing+=(s,e)=>{closing=true;timer.Stop();SystemEvents.SessionSwitch-=Session;Change("已结束");};
 }
 [STAThread]static int Main(string[] args){
    SetProcessDPIAware();
    Application.EnableVisualStyles();
    if(args.Contains("--selfcheck")){
        try{Smoke.Run();using(var f=new Reader())return f.Controls.Count>=6?0:2;}catch{return 3;}
    }
    bool first;
    using(var one=new Mutex(true,@"Local\PolarisWeComReadOnly",out first)){
        if(!first)return 0;
        Application.Run(new Reader());
    }
    return 0;
 }
}
