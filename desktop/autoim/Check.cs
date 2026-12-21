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
sealed class Row {
    public string state {get;set;}
    public int boxes {get;set;}
    public int messages {get;set;}
    public int incoming {get;set;}
    public int texts {get;set;}
    public int checks {get;set;}
    public int standard {get;set;}
    public int extra {get;set;}
    public int digitScore {get;set;}
    public int baseMs {get;set;}
    public int allMs {get;set;}
    public int elapsedMs {get;set;}
}
sealed class Check:Form {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    static readonly string Home=AppDomain.CurrentDomain.BaseDirectory;
    static readonly Rectangle TitleArea=Rectangle.FromLTRB(316,19,558,53);
    static readonly Rectangle ChatArea=Rectangle.FromLTRB(311,81,918,550);
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    readonly Button again=new Button();
    readonly Label status=new Label(), details=new Label();
    readonly List<Row> rows=new List<Row>();
    static byte[] Crop(Bitmap bmp) {
        using(var ms=new MemoryStream()) {
            foreach(var area in new[]{TitleArea,ChatArea}) {
                var data=bmp.LockBits(area,ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
                try {
                    var row=new byte[4*area.Width];
                    for(int i=0;i<area.Height;i++){
                        Marshal.Copy(IntPtr.Add(data.Scan0,i*data.Stride),row,0,row.Length);
                        ms.Write(row,0,row.Length);
                    }
                } finally {bmp.UnlockBits(data);}
            }
            return ms.ToArray();
        }
    }
    static Row Analyze(byte[] data) {
        var start=Stopwatch.StartNew();
        var psi=new ProcessStartInfo(Path.Combine(Home,@"runtime\python.exe"),"-I -B -X utf8 probe.py"){
            UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=Home,
            RedirectStandardError=true, RedirectStandardOutput=true, RedirectStandardInput=true
        };
        using(var child=Process.Start(psi)){
            var stdout=child.StandardOutput.ReadToEndAsync();
            child.ErrorDataReceived+=(s,e)=>{};
            child.BeginErrorReadLine();
            using(var input=child.StandardInput.BaseStream)input.Write(data,0,data.Length);
            if(!child.WaitForExit(65000)){child.Kill();return new Row{state="timeout"};}
            if(child.ExitCode!=0)return new Row{state="process"};
            string line=stdout.Result.Trim().Split('\n').Last();
            Row r=Json.Deserialize<Row>(line);
            if(r==null || !new[]{"ok","size","title","ocr_error"}.Contains(r.state))return new Row{state="invalid"};
            r.elapsedMs=(int)start.ElapsedMilliseconds;
            return r;
        }
    }
    static Row Read() {
        if(!WeWindow.Unlocked())return new Row{state="locked"};
        var wins=WeWindow.All();
        if(wins.Count!=1)return new Row{state="window"};
        var w=wins[0];
        if(w.W!=1080||w.H!=760||w.Dpi!=96)return new Row{state="size"};
        if(!w.Same())return new Row{state="changed"};
        using(var bmp=w.Paint(3)){
            if(bmp==null||!w.Same())return new Row{state="changed"};
            var result=Analyze(Crop(bmp));
            return w.Same()?result:new Row{state="changed"};
        }
    }
    static string ShowRow(Row r){
        if(r.state=="size")return "请恢复原窗口尺寸 1080 × 760 和 100% 缩放。";
        if(r.state=="title")return "未核实测试群标题，已跳过正文。";
        if(r.state=="window"||r.state=="locked"||r.state=="changed")return "请只保留一个可见的企业微信主窗口。";
        if(r.state!="ok")return "本轮未完成，请重新检测。";
        var tags=new[]{"数字 1","01","02","03"}.Where((s,i)=>(r.standard&(1<<i))!=0);
        string ids=string.Join("、",tags);
        return string.Format("原流程   {0}　·　{1:0.00} 秒\r\n单行补读   {2}　·　共识别 {3} 个消息框",
            ids.Length==0?"无命中":ids,r.allMs/1000.0,r.extra==1?"数字 1":"无新增",r.boxes);
    }
    void Save(string state){
        File.WriteAllText(Path.Combine(Home,"result.json"),Json.Serialize(new{state=state,rounds=rows}));
    }
    async void Run(){
        again.Enabled=false; rows.Clear(); details.Text="";
        try {
            Save("running");
            for(int i=0;i<2;i++){
                if(IsDisposed)return;
                status.Text="正在本机只读检测　"+(i+1)+" / 2";
                var r=await Task.Run(()=>Read());
                if(IsDisposed)return;
                rows.Add(r);
                details.Text+= "第 "+(i+1)+" 轮　"+ShowRow(r)+"\r\n\r\n";
                if(r.state!="ok")break;
                Save("running");
                if(i==0)await Task.Delay(2500);
            }
            if(IsDisposed)return;
            Save("done");
            status.Text=rows.Count==2&&rows.All(x=>x.state=="ok")?"两轮检测完成":"检测已停止";
        }catch{
            if(!IsDisposed)status.Text="检测失败，请检查运行环境";
            try{Save("error");}catch{}
        }finally{if(!IsDisposed)again.Enabled=true;}
    }
    Check(){
        Text="北极星 · AutoIM 只读测试";
        StartPosition=FormStartPosition.Manual;Location=new Point(12,30);
        Font=new Font("Microsoft YaHei UI",10);AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;ClientSize=new Size(430,325);
        status.SetBounds(17,17,400,35);status.Font=new Font(Font.FontFamily,13,FontStyle.Bold);
        status.ForeColor=Color.Teal;details.SetBounds(18,65,402,133);
        var tip=new Label{Text="仅检测「北极星测试群」可见内容。\r\n本机 OCR，不保存截图和正文，不切换会话、不回复。"};
        tip.SetBounds(18,208,400,48);
        again.SetBounds(18,265,188,42);again.Text="再次检测";again.Click+=(s,e)=>Run();
        var quit=new Button{Text="关闭"};quit.SetBounds(220,265,190,42);quit.Click+=(s,e)=>Close();
        Controls.AddRange(new Control[]{status,details,tip,again,quit});
        Shown+=(s,e)=>Run();
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==1&&args[0]=="--selfcheck"){
            using(var blank=new Bitmap(1080,760,PixelFormat.Format32bppRgb)){
                var row=Analyze(Crop(blank));return row.state=="title"?0:1;
            }
        }
        SetProcessDPIAware();Application.EnableVisualStyles();
        Application.Run(new Check());return 0;
    }
}
