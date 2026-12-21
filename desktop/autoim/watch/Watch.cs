using System;
using System.IO;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

static class Guard {
    public static bool ContentWindow(string name) { return name=="WeWorkWindow"; }
}
sealed class Sample {
#if INTEGRATED
    public string preview {get;set;}
    public string question {get;set;}
    public string actor {get;set;}
    public string sku {get;set;}
    public string draft {get;set;}
    public long until {get;set;}
    public string[] histories {get;set;}
    public int target {get;set;}
    public int targetX {get;set;}
    public int targetGroup {get;set;}
    public int[] titleBox {get;set;}
    public int[] chatBox {get;set;}
    public bool canScan {get;set;}
    public int[] listBox {get;set;}
#endif
    public string state {get;set;}
    public int group {get;set;}
    public int badge {get;set;}
    public int ms {get;set;}
    public int skipped {get;set;}
    public Dictionary<string,int> visible {get;set;}
    public Dictionary<string,int> delta {get;set;}
    public string local {get;set;}
}
sealed partial class Watch:Form {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
#if INTEGRATED
    static readonly string Home=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"AutoIM\Reader15");
#else
    static readonly string Home=AppDomain.CurrentDomain.BaseDirectory;
#endif
#if !INTEGRATED
    static readonly Rectangle TitleArea=Rectangle.FromLTRB(316,19,620,54);
    static readonly Rectangle[] Crops={Rectangle.FromLTRB(307,18,923,557),Rectangle.FromLTRB(60,64,306,758)};
#endif
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    readonly Label status=new Label(), subtitle=new Label(), stats=new Label(), notice=new Label();
    readonly TextBox box=new TextBox();
    readonly Button pause=new Button();
    readonly Stopwatch elapsed=new Stopwatch();
    readonly List<object> events=new List<object>();
    readonly Process host=Process.GetCurrentProcess();
    Process child;
    IntPtr handle;
    int pid,epoch,loops,heavy,failed,maxRss,added,moved,gaps,badges,prevGroup=-1,prevBadge=-1,stalls;
    string last="",mode="";
    bool stopped,quitting;
    double priorCpu,priorTime;
    int cpu,rss;
    static byte[] Crop(Bitmap bmp,params Rectangle[] list){
        using(var ms=new MemoryStream()){
            foreach(var r in list){
                var data=bmp.LockBits(r,ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
                try{
                    var row=new byte[4*r.Width];
                    for(int y=0;y<r.Height;y++){
                        Marshal.Copy(IntPtr.Add(data.Scan0,y*data.Stride),row,0,row.Length);
                        ms.Write(row,0,row.Length);
                    }
                }finally{bmp.UnlockBits(data);}
            }
            return ms.ToArray();
        }
    }
    static Process Worker(int minutes=5,bool preview=false){
#if INTEGRATED
        var psi=new ProcessStartInfo(Path.GetFullPath(Path.Combine(Home,@"..\runtime\python.exe")),"-I -B -X utf8 integrated.py"){
#else
        var psi=new ProcessStartInfo(Path.Combine(Home,@"..\runtime\python.exe"),"-I -B -X utf8 watch.py"){
#endif
            UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=Home,
            RedirectStandardError=true, RedirectStandardOutput=true, RedirectStandardInput=true
        };
#if INTEGRATED
        psi.EnvironmentVariables["POLARIS_PREVIEW"]=preview?"1":"0";
        psi.EnvironmentVariables["POLARIS_OBSERVE_MINUTES"]=minutes.ToString(System.Globalization.CultureInfo.InvariantCulture);
#endif
        var p=Process.Start(psi);
        p.ErrorDataReceived+=(s,e)=>{};
        p.BeginErrorReadLine();
        return p;
    }
    static async Task<Sample> Ask(Process p,byte[] bytes){
        await p.StandardInput.BaseStream.WriteAsync(bytes,0,bytes.Length);
        await p.StandardInput.BaseStream.FlushAsync();
        for(int i=0;i<10;i++){
            var line=await p.StandardOutput.ReadLineAsync();
            if(line==null)throw new IOException();
            if(line.StartsWith("{"))return Json.Deserialize<Sample>(line);
        }
        throw new IOException();
    }
    void Release(){
        var p=child;child=null;
        if(p!=null){
            try{if(!p.HasExited)p.Kill();}catch{}
            p.Dispose();
        }
        handle=IntPtr.Zero;
        pid=0;
        priorTime=0;
    }
    async Task<Sample> Acquire(int run){
        if(!WeWindow.Unlocked())return new Sample{state="locked"};
        var wins=WeWindow.All();
        if(wins.Count!=1)return new Sample{state="window"};
        var w=wins[0];
#if INTEGRATED
        return await AdaptiveSample(w,run);
#else
        if(w.W!=1080||w.H!=760||w.Dpi!=96)return new Sample{state="size"};
        if(!w.Same())return new Sample{state="changed"};
        if(handle!=w.Handle||pid!=w.Pid){Release();handle=w.Handle;pid=w.Pid;box.Clear();}
        byte[] frame,header;
        using(var bmp=w.Paint(3)){
            if(bmp==null||!w.Same())return new Sample{state="changed"};
            frame=Crop(bmp,Crops);header=Crop(bmp,TitleArea);
        }
        if(previous==null||!header.SequenceEqual(previous)){box.Clear();subtitle.Text="核对群标题中";previous=header;}
        if(child==null)child=Worker();
        var job=Ask(child,frame);
        if(await Task.WhenAny(job,Task.Delay(45000))!=job)throw new TimeoutException();
        var sample=await job;
        if(run!=epoch||!w.Same())return new Sample{state="changed"};
        using(var now=w.Paint(3)){
            if(now==null||!w.Same()||!header.SequenceEqual(Crop(now,TitleArea)))return new Sample{state="changed"};
        }
        return sample;
#endif
    }
#if !INTEGRATED
    byte[] previous;
#endif
    void Measure(){
        host.Refresh();
        long usage=host.WorkingSet64;
        double total=host.TotalProcessorTime.TotalMilliseconds;
        if(child!=null&&!child.HasExited){
            child.Refresh();usage+=child.WorkingSet64;total+=child.TotalProcessorTime.TotalMilliseconds;
        }
        double now=elapsed.Elapsed.TotalMilliseconds;
        cpu=priorTime>0&&now>priorTime?(int)Math.Max(0,Math.Round((total-priorCpu)*1000/(now-priorTime)/Environment.ProcessorCount)):0;
        priorTime=now;priorCpu=total;
        rss=(int)(usage/1048576);
        maxRss=Math.Max(maxRss,rss);
    }
    void Save(string state){
        // Only an explicit numeric allow-list plus locally defined status codes crosses the desktop boundary.
        var data=new{state=state,sec=(int)elapsed.Elapsed.TotalSeconds,loops,heavy,failed,stalls,
            rss,maxRss,cpu,added,moved,gaps,badges,mode=mode,
#if INTEGRATED
            reloads,allowReload=autoReload.Checked?1:0,share=shareDetails.Checked?1:0,
            trial=TrialFlag,polling=poll.Checked?1:0,worker=child==null?0:1,
#endif
            events=events};
        File.WriteAllText(Path.Combine(Home,"summary.json"),Json.Serialize(data));
    }
    static int N(Dictionary<string,int> m,string k){return m!=null&&m.ContainsKey(k)?m[k]:0;}
#if !INTEGRATED
    static string GroupLabel(int g){return g==1?"北极星测试群":g==2?"北极星测试群2":"未绑定";}
#endif
    static string Message(string s){
        switch(s){
            case "back":return "正在补读并核对聊天位置";
            case "base":return "已建立基线";
            case "gap":return "疑似漏读，已保留快照";
            case "checking":return "正在复核消息顺序";
            case "blind":return "未读到原有消息，等待恢复";
            case "scroll":return "查看历史中，暂停计数";
            case "append":return "发现尾部新增";
            case "shift":return "有待核对消息";
            case "idle":case "same":return "连续观察中";
            case "sizing":return "正在适应窗口，暂缓切换";
            case "reframe":return "已适应新布局";
            case "size":return "聊天区域过小或大小超出范围";
            case "layout":return "未核实聊天区边界，已停读";
            case "storage":return "历史记录暂不可用，已停读";
            case "title":return "当前群未核实，停读正文";
            case "changed":return "窗口变化，正在核对";
            case "locked":return "电脑锁定，已停读";
            case "window":return "等待一个可见的企业微信主窗口";
            default:return "无法读取，稍后再试";
        }
    }
    void UpdateSample(Sample r){
        loops++;
        mode=r.state;
        int count=N(r.delta,"count");
        if(mode=="append")added+=count;
        if(mode=="shift")moved+=count;
        if(mode=="gap")gaps++;
        if(mode=="error")failed++;
        if(r.group!=0&&mode!="idle")heavy++;
        if(r.badge!=0)badges|=1<<(r.badge-1);
        bool decisionChange=false;
#if INTEGRATED
        decisionChange=DecisionChanged(r);
#endif
        if(decisionChange||prevGroup!=r.group||prevBadge!=r.badge||mode!=last&&mode!="idle"||
                (mode!="idle"&&mode!="title"&&mode!="layout"&&mode!="window"&&mode!="locked")){
            events.Add(new{t=(int)elapsed.Elapsed.TotalSeconds,s=mode,g=r.group,b=r.badge,ms=r.ms,
                skip=r.skipped,v=r.visible,d=r.delta});
            if(events.Count>48)events.RemoveAt(0);
        }
        prevGroup=r.group;prevBadge=r.badge;last=mode;
        status.Text=Message(mode);
        subtitle.Text=GroupLabel(r.group)+(r.badge==0?"":"   ·   "+GroupLabel(r.badge)+" 有未读标记");
        box.Text=r.local??"";
        stats.Text=string.Format("可见 {0} 条   收 {1}   发 {2}   昵称 {3}   @文字 {4}\r\n尾部新增 {5}   滚动待核 {6}   间断 {7}    已观察 {8} 秒",
            N(r.visible,"count"),N(r.visible,"in"),N(r.visible,"out"),N(r.visible,"named"),
            N(r.visible,"mention"),added,moved,gaps,(int)elapsed.Elapsed.TotalSeconds);
#if INTEGRATED
        RefreshPane(r);
#endif
        r.local=null;
        if(r.group==0&&mode!="title"&&mode!="layout"&&mode!="sizing")Release();
        Save("running");
    }
    void Halt(string reason){
        epoch++;stopped=true;Release();box.Clear();subtitle.Text="";
#if !INTEGRATED
        previous=null;
#endif
        status.Text=reason=="expired"?"本轮已结束":"观察已暂停";
        pause.Text="继续观察";
#if INTEGRATED
        EndSession();
#endif
        try{Save(reason);}catch{status.Text="无法写入统计，请检查权限";}
    }
    async void Run(){
        int run=++epoch;
        stopped=false;pause.Text="暂停并清空";
        status.Text="正在核对测试群";last="";prevGroup=-1;
        if(elapsed.Elapsed.TotalMinutes>=Limit){
            elapsed.Restart();events.Clear();loops=heavy=failed=maxRss=added=moved=gaps=badges=stalls=0;
        }else elapsed.Start();
        while(!quitting&&run==epoch){
            if(elapsed.Elapsed.TotalMinutes>=Limit){Halt("expired");return;}
#if INTEGRATED
            if(!allowed()){Halt("blocked");return;}
#endif
            try{
#if INTEGRATED
                CheckReload();
#endif
                var sample=await Acquire(run);
                if(quitting||run!=epoch)return;
                Measure();UpdateSample(sample);
#if INTEGRATED
                if(sample.state=="storage"||failRow>=3){Halt("error");return;}
#endif
            }catch(Exception e){
                if(quitting||run!=epoch)return;
                if(e is TimeoutException)stalls++;
                Release();
                try{UpdateSample(new Sample{state="error"});}catch{Halt("error");return;}
            }
#if INTEGRATED
            await Task.Delay(scanGroup!=0?410:mode=="error"?5000:1200);
#else
            await Task.Delay(mode=="error"?5000:1200);
#endif
        }
    }
#if !INTEGRATED
    const double Limit=30;
    Watch(){
        Text="北极星 · AutoIM 连续只读 0.7.1";
        StartPosition=FormStartPosition.Manual;Location=new Point(8,18);
        Font=new Font("Microsoft YaHei UI",10);AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;ClientSize=new Size(418,447);
        status.SetBounds(15,14,395,32);status.Font=new Font(Font.FontFamily,13,FontStyle.Bold);
        status.ForeColor=Color.Teal;subtitle.SetBounds(16,52,392,26);
        box.SetBounds(16,82,386,155);box.ReadOnly=true;box.Multiline=true;box.TabStop=false;
        box.ShortcutsEnabled=false;box.ScrollBars=ScrollBars.Vertical;box.BackColor=Color.White;
        stats.SetBounds(16,250,390,56);
        notice.SetBounds(16,310,396,70);notice.ForeColor=Color.DimGray;
        notice.Text="只看两个测试群，展示最近 5 条可见候选。\r\n不点击、不回复、不保存正文。@ 与昵称仅为图像识别。\r\n30 分钟后自动停止，关闭窗口立即停止。";
        pause.SetBounds(16,387,187,43);pause.Click+=(s,e)=>{if(stopped)Run();else Halt("paused");};
        var quit=new Button{Text="结束观察"};quit.SetBounds(215,387,187,43);quit.Click+=(s,e)=>Close();
        Controls.AddRange(new Control[]{status,subtitle,box,stats,notice,pause,quit});
        FormClosing+=(s,e)=>{quitting=true;Halt("closed");};
        Shown+=(s,e)=>Run();
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==1&&args[0]=="--selfcheck"){
            using(var blank=new Bitmap(1080,760,PixelFormat.Format32bppRgb))
            using(var proc=Worker()){
                try{
                    var data=Crop(blank,Crops);
                    for(int i=0;i<2;i++){
                        var task=Ask(proc,data);
                        if(!task.Wait(45000)||task.Result.state!="layout")return 2;
                    }
                    return 0;
                }finally{if(!proc.HasExited)proc.Kill();}
            }
        }
        bool first;
        using(var gate=new System.Threading.Mutex(true,@"Local\PolarisAutoIMWatch",out first)){
            if(!first)return 3;
            SetProcessDPIAware();Application.EnableVisualStyles();Application.Run(new Watch());return 0;
        }
    }
#endif
}
