// Local operator only. The OCR worker receives pixels, never commands from a remote job.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

sealed partial class Batch02 : StationDesktop {
    static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                             @"Polaris\send-tests\batch02");
    static readonly string Report=Path.GetFullPath(Path.Combine(Home,@"..\..\batch02.json"));
    readonly CheckBox confirm=new CheckBox();
    readonly Label status=new Label(),progress=new Label();
    readonly BatchPlan plan;
    readonly Stopwatch clock=new Stopwatch();
    Process worker;
    bool busy,halted;
    uint tick;
    string phase="idle",issue="";
    void Record(string state){
        phase=state;
        var payload=json.Serialize(new{v=5,phase,issue,verified=plan.Step,pending=plan.Pending,
            target=plan.Step<6?BatchPlan.Target(plan.Step):0,events=plan.Events,at=DateTimeOffset.Now.ToString("o")});
        // Only this pre-created file is writable in ProgramData. It is never read as input.
        using(var file=new FileStream(Report,FileMode.Truncate,FileAccess.Write,FileShare.Read)){
            var data=Encoding.UTF8.GetBytes(payload);
            file.Write(data,0,data.Length);
            file.Flush(true);
        }
    }
    void ShowStep(string state,string text){
        Record(state);
        progress.Text=String.Format("B 已核对 {0} / 6    ·    {1}",plan.Step,
            plan.Step==6?"本轮结束":(plan.Step<3?"列表定位":"搜索定位")+"  "+BatchPlan.Name(BatchPlan.Target(plan.Step)));
        status.Text=text;
    }
    void Check(bool focus){
        Require(!halted&&!IsDisposed&&confirm.Checked&&clock.ElapsedMilliseconds<900000,"已停止或本轮超时。");
        Require(bound!=null&&bound.Same()&&GetForegroundWindow()==bound.Handle,"请保持企业微信在前台，勿移动或遮挡。");
        Require(InputTick()==tick,"检测到人工操作，已停止。");
        CheckObserver();
        if(focus)FocusedControl();
    }
    const int OcrTimeout=30000;
    Task<Scan> Read(int step,char op,string expected){return ReadOnce(step,op,expected);}
    async Task Submit(int i){
        ShowStep("target","复核群标题和空白输入框…");
        var blank=await Read(i,'E',"blank");
        ClickChecked(blank,IntPtr.Zero,-1);
        await Task.Delay(400);
        var editor=FocusedControl();
        var focused=await Read(i,'E',"blank");
        Same(blank,focused);
        ShowStep("draft","核实草稿「"+BatchPlan.Marker(i)+"」与发送按钮…");
        TypeFixed(i,false,editor);
        await Task.Delay(620);
        var draft=await Read(i,'D',"ready");
        Same(focused,draft);
        ClickChecked(draft,editor,i);
    }
    async Task Verify(int i){
        ShowStep("checking","核对右侧气泡与空输入框，不重复点击。");
        await Task.Delay(2400);
        var first=await Read(i,'V',"bubble");
        await Task.Delay(1900);
        var last=await Read(i,'V',"bubble");
        Same(first,last);
        plan.Verify(i);
        ShowStep(plan.Step==6?"finished":"interval",plan.Step==6?
            "B 已核对 6 个编号。请由另一端核实收件。":"本机气泡已核对，等待 30 秒。");
    }
    async Task Run(){
        var wins=WeWindow.All();
        Require(wins.Count==1,"请只保留一个企微主窗口。");
        bound=wins[0];
        ShowStep("arming","请松开 F7，此后保持 B 空闲，按 F10 随时停止。");
        await Task.Delay(900);
        Require((GetAsyncKeyState(0x76)&0x8000)==0,"请松开 F7。");
        tick=InputTick();
        Check(false);
        worker=LaunchModule(Home,"inspect02.py");
        while(plan.Step<BatchPlan.Count){
            int i=plan.Step;
            if(!plan.Pending){
                if(plan.Remaining>0)Record("interval");
                while(plan.Remaining>0){
                    Check(false);
                    status.Text="本机核对通过。还有 "+((plan.Remaining+999)/1000)+" 秒开始下一步。F10 停止";
                    await Task.Delay(250);
                }
                await Navigate(i);
                await Submit(i);
            }
            // A reserved marker can only enter read-only verification after a restart.
            await Verify(i);
        }
    }
    async void StartRun(){
        if(busy||halted||!confirm.Checked||plan.Step>=6)return;
        busy=true;
        clock.Restart();
        try{await Run();}
        catch(Exception ex){
            var reason=ex is InvalidOperationException?ex.Message:"本机检查出错，请保留当前画面。";
            if(!IsDisposed){
                status.ForeColor=Color.DarkRed;
                status.Text="已停止  "+phase+" "+issue+"\r\n"+reason+
                    (plan.Pending?" 编号已锁定，不会再次发送。":" 本步未发送。");
            }
            try{Record("stopped-"+phase);}catch{}
        }finally{
            halted=true;
            if(!IsDisposed){UnregisterHotKey(Handle,7);UnregisterHotKey(Handle,10);confirm.Enabled=false;}
            ReleaseWorker();
        }
    }
    void ReleaseWorker(){
        if(worker!=null){try{worker.StandardInput.Close();worker.Dispose();}catch{}worker=null;}
    }
    protected override void WndProc(ref Message msg){
        if(msg.Msg==0x312){
            if(msg.WParam.ToInt32()==7)StartRun();
            if(msg.WParam.ToInt32()==10){halted=true;status.Text="已要求停止。";if(!busy)Close();}
            return;
        }
        base.WndProc(ref msg);
    }
    Batch02(BatchPlan plan){
        this.plan=plan;
        Text="北极星 · B 发送测试 02–07 · 搜索修订 3";
        BackColor=Color.White;Font=new Font("Microsoft YaHei UI",10);
        StartPosition=FormStartPosition.Manual;Location=new Point(12,40);TopMost=true;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        ClientSize=new Size(462,362);
        progress.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
        progress.ForeColor=Color.Teal;progress.Bounds=new Rectangle(17,16,431,32);
        Controls.Add(progress);
        Controls.Add(new Label{Text="列表     02 → 二群       03 → 三群       04 → 一群\r\n搜索     05 → 二群       06 → 三群       07 → 一群\r\n正文     北极星发送测试 + 两位编号",
            Bounds=new Rectangle(18,55,426,86),BackColor=Color.FromArgb(232,244,245),Padding=new Padding(9)});
        int start=plan.Pending?BatchPlan.Target(plan.Step):BatchPlan.Previous(plan.Step);
        Controls.Add(new Label{Text="先暂停轮询，群名完整可见，输入框留空。\r\n勾选后点「"+BatchPlan.Name(start)+"」输入框，按 F7 开始。\r\n核对后间隔 30 秒，保持 B 空闲，F10 停止。",
            Bounds=new Rectangle(18,152,430,74)});
        confirm.Text="已确认北极星账号和三个测试群无重名，执行剩余步骤";
        confirm.Bounds=new Rectangle(18,225,440,38);Controls.Add(confirm);
        status.Bounds=new Rectangle(18,276,424,80);status.ForeColor=Color.Teal;Controls.Add(status);
        confirm.CheckedChanged+=(s,e)=>{
            if(busy){halted=true;return;}
            UnregisterHotKey(Handle,7);UnregisterHotKey(Handle,10);
            if(confirm.Checked&&(!RegisterHotKey(Handle,7,0x4000,0x76)||!RegisterHotKey(Handle,10,0x4000,0x79))){
                confirm.Checked=false;status.Text="快捷键被占用，请退出后检查。";return;
            }
            status.Text=confirm.Checked?"请点击指定群的空输入框，按 F7。":"快捷键未启用。";
        };
        FormClosing+=(s,e)=>{halted=true;if(busy&&plan.Step<6){try{Record("closed-"+phase);}catch{}}};
        FormClosed+=(s,e)=>ReleaseWorker();
        ShowStep("idle",plan.Pending?"本编号已锁定，只复查右侧气泡。未核实就停止。":"尚未开始。首条之前请先确认群和账号。");
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==1&&args[0]=="--self-test")
            return typeof(Batch02).Assembly.GetManifestResourceNames().Contains("inspect02.py")?BatchPlan.Test():10;
        if(args.Length!=0||!IsStationB()||!Directory.Exists(Home))return 2;
        SetProcessDPIAware();Application.EnableVisualStyles();
        bool first;
        using(var gate=new System.Threading.Mutex(true,@"Local\Polaris-Test-02-07",out first)){
            if(!first){MessageBox.Show("本轮测试已经打开。","北极星");return 3;}
            try{
                var plan=new BatchPlan(Root);
                if(plan.Step==6){MessageBox.Show("本轮已核对全部编号，不会重发。","北极星");return 0;}
                Application.Run(new Batch02(plan));return 0;
            }catch(Exception){
                MessageBox.Show("无法检查测试记录或状态文件，已停止。","北极星");return 4;
            }
        }
    }
}
