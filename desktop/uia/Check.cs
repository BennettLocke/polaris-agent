using System;
using System.Text;
using System.IO;
using System.Web.Script.Serialization;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Collections.Generic;

sealed class Check:Form {
 [DllImport("user32.dll")]static extern bool SetProcessDPIAware();
 readonly Label summary=new Label(),desc=new Label();
 readonly Button repeat=new Button();
 readonly List<Evidence> samples=new List<Evidence>();
 string fixture="pending";
 string file;
 bool self,done;
 static int exit=2;
 void Save(string state){
    try{
       var bytes=Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(new {
           v=1,stamp=DateTimeOffset.UtcNow.ToUnixTimeSeconds(),state,fixture,samples
       }));
       using(var dst=new FileStream(file,self?FileMode.Create:FileMode.Truncate,FileAccess.Write,FileShare.Read)){
           dst.Write(bytes,0,bytes.Length);
       }
    }catch(IOException){}catch(UnauthorizedAccessException){}
 }
 static string Describe(Evidence s){
   var label="UIA"+s.api+" · ";
   if(!s.complete)return label+(s.state=="resize"?"请恢复测试窗口原大小":s.state=="missing"?"请打开一个企微主窗口":"本轮未完成");
   return label+"控件 "+s.nodes+"  ·  "+(!s.title?"未匹配群标题":s.hit==0?"仅匹配标题":(s.hit&3)==3?"读到测试 01 和 02":"只读到部分标记");
 }
 async void Run(){
    if(!repeat.Enabled)return;
    repeat.Enabled=false;done=false;samples.Clear();
    summary.Text="正在检测两种 UIA 读取方式…";
    desc.Text="先用虚构数据检查读取功能。";
    Save("starting");
    try{
       using(var sample=new Fixture()){
           sample.Show();
           await Task.Delay(300);
           fixture=await sample.CheckSample();
           sample.Close();
       }
       if(fixture!="ok" && self){
          summary.Text="控件样例未通过";desc.Text=fixture;Save("fixture-failed");Close();return;
       }
       if(self){exit=0;Save("self-ok");Close();return;}
       desc.Text="正在核对「北极星测试群」与两条测试消息。";
       for(int n=0;n<2;n++){
          foreach(int api in new[]{3,2}){
             int pid;IntPtr h=Probe.Target(out pid);
             var s=await Task.Run(()=>Probe.Measure(h,pid,api,false));
             if(IsDisposed)return;
             samples.Add(s);Save("sampling");
          }
          desc.Text=Describe(samples[n*2])+Environment.NewLine+Describe(samples[n*2+1]);
          if(n==0)await Task.Delay(2800);
       }
       bool ok=samples.Exists(s=>s.complete&&s.title&&(s.hit&3)==3);
       bool finished=samples.TrueForAll(s=>s.complete);
       summary.Text=fixture!="ok"?"对照未通过，本次结果待复核":ok?"已直接读到两条测试消息":finished?"未直接读全两条测试消息":"检查未完成，请核对窗口";
       done=true;Save("done");
    }catch(Exception ex){
       summary.Text="检查未完成";desc.Text=ex.GetType().Name;Save("error-"+ex.GetType().Name);if(self)Close();
    }finally{if(!IsDisposed)repeat.Enabled=true;}
 }
 Check(bool check){
    self=check;
    file=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,self?"self.json":"result.json");
    Text="北极星 · UIA 只读检测";
    Font=new Font("Microsoft YaHei UI",10);
    ForeColor=Color.FromArgb(20,55,65);
    StartPosition=FormStartPosition.Manual;
    Location=new Point(28,54);
    ClientSize=new Size(439,232);
    FormBorderStyle=FormBorderStyle.FixedDialog;
    MaximizeBox=false;
    if(self){Opacity=0;ShowInTaskbar=false;}
    summary.SetBounds(16,14,402,30);
    summary.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
    summary.ForeColor=Color.FromArgb(5,100,89);
    desc.SetBounds(16,60,410,60);
    var notice=new Label{Text="只检测指定测试标记 · 不截图、不输入、不回复"};
    notice.SetBounds(16,129,407,27);
    repeat.SetBounds(16,174,190,38);repeat.Text="再次检测";repeat.Click+=(s,e)=>Run();
    var quit=new Button{Text="关闭"};quit.SetBounds(227,174,190,38);quit.Click+=(s,e)=>Close();
    Controls.AddRange(new Control[]{summary,desc,notice,repeat,quit});
    Shown+=(s,e)=>Run();
    FormClosing+=(s,e)=>{if(!done&&!self)Save("stopped");};
 }
 [STAThread]static int Main(string[] args){
    SetProcessDPIAware();
    Application.EnableVisualStyles();
    bool self=args.Length==1&&args[0]=="--selfcheck";
    Application.Run(new Check(self));return self?exit:0;
 }
}
