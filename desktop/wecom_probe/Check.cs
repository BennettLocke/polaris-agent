using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using System.Drawing;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

sealed class ResultRow{
 public string status {get;set;}
 public int mask {get;set;}
 public bool title {get;set;}
 public bool listed {get;set;}
 public int records {get;set;}
 public int nodes {get;set;}
}
sealed class Result{
 public string state {get;set;}
 public ResultRow fixture {get;set;}
 public List<ResultRow> runs {get;set;}
}
sealed class Check:Form{
 [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
 [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
 [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd,StringBuilder s,int length);
 delegate bool Handler(IntPtr h,IntPtr z);
 [DllImport("user32.dll")] static extern bool EnumWindows(Handler fn,IntPtr z);
 [DllImport("user32.dll")] static extern IntPtr OpenInputDesktop(uint flags,bool inherit,uint access);
 [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr h);
 readonly static string Dir=AppDomain.CurrentDomain.BaseDirectory;
 readonly JavaScriptSerializer json=new JavaScriptSerializer();
 readonly Label message=new Label(),details=new Label();
 readonly Button again=new Button();
 static int exitCode=2;
 bool self;
 string file;
 IntPtr FindTarget(out int pid){
    pid=0;
    if(self)return IntPtr.Zero;
    var desk=OpenInputDesktop(0,false,1);
    if(desk==IntPtr.Zero)return IntPtr.Zero;
    CloseDesktop(desk);
    int current=Process.GetCurrentProcess().SessionId;
    var ids=new HashSet<int>(Process.GetProcessesByName("WXWork").Where(p=>p.SessionId==current).Select(p=>p.Id));
    var matches=new List<IntPtr>();
    EnumWindows(delegate(IntPtr h,IntPtr z){
        int proc;GetWindowThreadProcessId(h,out proc);
        if(ids.Contains(proc)&&IsWindowVisible(h)&&!IsIconic(h)){
            var name=new StringBuilder(96);GetClassName(h,name,96);
            if(name.ToString()=="WeWorkWindow")matches.Add(h);
        }
        return true;
    },IntPtr.Zero);
    if(matches.Count!=1)return IntPtr.Zero;
    GetWindowThreadProcessId(matches[0],out pid);
    return matches[0];
 }
 void Write(string text){
    try{if(self||File.Exists(file))File.WriteAllText(file,text,new UTF8Encoding(false));}catch(IOException){}catch(UnauthorizedAccessException){}
 }
 string Read(string args){
    var start=new ProcessStartInfo(Path.Combine(Dir,"runtime","python.exe"),"-I -B read_probe.py "+args);
    start.WorkingDirectory=Path.Combine(Dir,"runtime");
    start.UseShellExecute=false; start.RedirectStandardOutput=true; start.RedirectStandardError=true;
    start.CreateNoWindow=true;
    using(var p=Process.Start(start)){
       var output=p.StandardOutput.ReadToEndAsync();
       var errors=p.StandardError.ReadToEndAsync();
       if(!p.WaitForExit(45000)){p.Kill();throw new TimeoutException();}
       var lines=output.Result.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries);
       if(p.ExitCode!=0||lines.Length==0)throw new InvalidDataException();
       return lines.Last();
    }
 }
 async void Run(){
    if(!again.Enabled)return;
    again.Enabled=false;message.Text="正在核对样例和企微窗口…";details.Text="请让测试群保持可见，约需 10 秒。";
    Write("{\"state\":\"running\"}");
    try{
       int pid;var h=FindTarget(out pid);
       string args=Handle.ToInt64()+" "+Process.GetCurrentProcess().Id+" "+h.ToInt64()+" "+pid;
       string response=await Task.Run(()=>Read(args));
       var r=json.Deserialize<Result>(response);
       if(IsDisposed)return;
       Write(response);
       if(r.state!="done"||r.fixture==null||r.fixture.mask!=3){
          message.Text="对照检查未通过，暂不能判断";details.Text=r.state;return;
       }
       exitCode=0;
       if(h==IntPtr.Zero||r.runs.Count==0){
          message.Text="样例通过 · 未找到唯一企微窗口";details.Text="请确认企业微信可见后再试。";return;
       }
       var last=r.runs.Last();
       bool ok=r.runs.All(x=>x.mask==3);
       message.Text=ok?"已读到企微测试 01 和 02":last.status=="no_message_list"?"未找到企微消息列表":"未读全企微测试 01 和 02";
       details.Text="样例通过 · 企微检测 "+r.runs.Count+" 轮    群标题"+(last.title?"匹配":"未匹配")+Environment.NewLine+
          "消息列表"+(last.listed?"可见":"不可见")+"    读取记录 "+last.records+" 条";
    }catch(Exception e){
       message.Text="检测未完成";details.Text=e.GetType().Name;Write("{\"state\":\"error_"+e.GetType().Name+"\"}");
    }finally{if(!IsDisposed){again.Enabled=true;if(self)Close();}}
 }
 Check(bool check){
    self=check;
    file=Path.Combine(Dir,self?"self.json":"result.json");
    Text="北极星 · wecom-automation 0.2.1";
    AutoScaleMode=AutoScaleMode.None;Font=new Font("Microsoft YaHei UI",10);
    StartPosition=FormStartPosition.Manual;Location=new Point(20,65);
    ClientSize=new Size(446,384);FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
    if(self){ShowInTaskbar=false;Opacity=0;}
    var tip=new Label{Text="下方是本程序的对照样例，不是企业微信读取结果。"};
    tip.SetBounds(15,12,418,24);
    var head=new Panel{AccessibleName="chat_head_view"};
    head.SetBounds(15,41,410,27);
    var group=new Label{Text="北极星测试群",AccessibleName="北极星测试群"};
    group.SetBounds(0,0,235,24);head.Controls.Add(group);
    var rows=new ListBox{AccessibleName="消息",TabStop=false,IntegralHeight=false};
    rows.SetBounds(15,70,415,62);
    rows.Items.Add("样本甲 2026-12-19 10:10:10 北极星只读测试01");
    rows.Items.Add("样本乙 2026-12-19 10:11:11 北极星只读测试02");
    message.SetBounds(15,153,418,36);message.ForeColor=Color.Teal;message.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
    details.SetBounds(15,197,417,54);
    var notice=new Label{Text="只读 UIA · 不翻页、不截图、不回复"};
    notice.SetBounds(15,268,413,25);
    again.SetBounds(15,313,202,43);again.Text="再次检测";again.Click+=(s,e)=>Run();
    var quit=new Button{Text="关闭"};quit.SetBounds(229,313,201,43);quit.Click+=(s,e)=>Close();
    Controls.AddRange(new Control[]{tip,head,rows,message,details,notice,again,quit});
    Shown+=async (s,e)=>{await Task.Delay(400);if(!IsDisposed)Run();};
 }
 [STAThread]static int Main(string[] args){
    SetProcessDPIAware();Application.EnableVisualStyles();
    bool self=args.Length==1&&args[0]=="--selfcheck";
    Application.Run(new Check(self));return self?exitCode:0;
 }
}
