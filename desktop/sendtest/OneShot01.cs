// Isolated B desktop test. No delivery endpoint, queue, background trigger or free text.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

sealed class OneShot01 : StationDesktop {
    const string Marker="北极星发送测试01", Group="北极星测试群";
    static readonly string Record=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                                @"Polaris\send-tests\one-01.attempt");
    sealed class Scan {
        public string state {get;set;}
        public int[] title {get;set;}
        public int[] entry {get;set;}
        public int x {get;set;}
        public int y {get;set;}
    }
    readonly CheckBox confirm=new CheckBox();
    readonly Label status=new Label();
    readonly Stopwatch clock=Stopwatch.StartNew();
    Process worker;
    bool busy,attempted;
    long expires;
    IntPtr editor;
    byte[] title;
    Rectangle titleRect;

    static void Reserve(string path){
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            var data=Encoding.UTF8.GetBytes(DateTimeOffset.Now.ToString("o")+" 01 attempted");
            file.Write(data,0,data.Length);
            file.Flush(true);
        }
    }
    static string Reason(string code){
        switch(code){
            case "title":return "群标题不匹配，请确认是一群，群名末尾没有数字。";
            case "layout":case "size":return "无法定位聊天区或输入框。请保持企微正常窗口。";
            case "button":return "没有确认发送按钮。请保留草稿，未点击。";
            case "empty":return "未读到测试文字。请核对输入框。";
            default:return "已有草稿或正文不匹配，保留原状。";
        }
    }
    void Stable(){
        Require(!IsDisposed&&confirm.Checked&&bound!=null&&bound.Same()&&
            GetForegroundWindow()==bound.Handle,"请保持一群输入框在前台，勿切换应用。");
        CheckObserver();
    }
    static Process LaunchReader(string home){return LaunchModule(home,"inspect01.py");}
    void BeginWorker(){
        if(worker!=null&&!worker.HasExited)return;
        worker=LaunchReader(Home);
    }
    async Task<Scan> Inspect(bool initial){
        Stable();
        BeginWorker();
        using(var b=bound.Paint(3)){
            Require(b!=null,"无法读取企微窗口。");
            int width=b.Width,height=b.Height,dpi=bound.Dpi;
            byte[] data=Pixels(b,new Rectangle(0,0,width,height));
            var proc=worker;
            var io=Task.Run(()=>{
                var writer=new BinaryWriter(proc.StandardInput.BaseStream);
                writer.Write(Encoding.ASCII.GetBytes("WCA9"));writer.Write(width);writer.Write(height);
                writer.Write(dpi);writer.Write(data);writer.Flush();
                return proc.StandardOutput.ReadLine();
            });
            Require(await Task.WhenAny(io,Task.Delay(25000))==io,"识别超时，关闭后再检查。");
            string line=await io;
            Require(line!=null&&line.Length<600,"识别服务不可用。");
            Scan s=json.Deserialize<Scan>(line);
            Require(s!=null&&(s.state=="ready"||(initial&&s.state=="empty")),Reason(s==null?"":s.state));
            Stable();
            Require(editor==FocusedControl(),"输入焦点改变，已停止。");
            var heading=BoundsOf(s.title);
            if(initial){titleRect=heading;title=Pixels(b,heading);}
            Require(heading==titleRect&&title.SequenceEqual(Pixels(b,heading)),"会话已改变。");
            var entry=BoundsOf(s.entry);
            using(var now=bound.Paint(3)){
                Require(now!=null&&title.SequenceEqual(Pixels(now,heading))&&
                    SameEntry(Pixels(b,entry),Pixels(now,entry),entry.Width),"群名或输入内容发生变化。");
            }
            return s;
        }
    }
    async Task Prepare(){
        expires=0;
        var windows=WeWindow.All();
        Require(windows.Count==1,"请只保留一个可见的企微主窗口。");
        bound=windows[0];Stable();editor=FocusedControl();
        var s=await Inspect(true);
        if(s.state=="empty"){
            foreach(char c in Marker){
                Stable();
                Require(editor==FocusedControl(),"输入焦点已变。");
                IntPtr result;
                Require(SendMessageTimeout(editor,0x102,new IntPtr((int)c),new IntPtr(1),0x22,400,out result)!=IntPtr.Zero,
                        "写入未确认，未点击。请检查输入框。");
            }
            await Task.Delay(350);
            await Inspect(false);
        }
        expires=clock.ElapsedMilliseconds+60000;
        status.Text="草稿核对通过。请亲自检查账号、群名和文字，确认无误后在企微按 F9。";
    }
    async Task Submit(){
        Require(expires>clock.ElapsedMilliseconds,"请先在一群按 F8 检查草稿。");
        long deadline=expires;expires=0;
        var s=await Inspect(false);
        Stable();
        Require(clock.ElapsedMilliseconds<deadline&&editor==FocusedControl()&&s.x>0&&s.y>0&&
                s.x<bound.W&&s.y<bound.H,"核对超时或焦点已变。");
        Point p=new Point(s.x,s.y);
        Require(ClientToScreen(bound.Handle,ref p),"按钮位置已变。");
        IntPtr button=WindowFromPoint(p);
        uint pid;
        Require(button!=IntPtr.Zero&&GetAncestor(button,2)==bound.Handle&&
                GetWindowThreadProcessId(button,out pid)!=0&&pid==bound.Pid&&ScreenToClient(button,ref p)
                &&p.X>=0&&p.Y>=0&&p.X<bound.W&&p.Y<bound.H,"按钮有遮挡，停止测试。");
        var pos=new IntPtr((p.Y<<16)|p.X);
        Stable();
        Require(editor==FocusedControl(),"输入焦点已变。");
        Reserve(Record);
        attempted=true;
        IntPtr result;
        var down=SendMessageTimeout(button,0x201,new IntPtr(1),pos,0x22,400,out result);
        var up=SendMessageTimeout(button,0x202,IntPtr.Zero,pos,0x22,400,out result);
        status.Text=(down==IntPtr.Zero||up==IntPtr.Zero?"点击结果不明。":"已尝试点击一次。")+
            "请用另一端核对是否收到。不要重发。";
        UnregisterHotKey(Handle,8);UnregisterHotKey(Handle,9);
        confirm.Enabled=false;
    }
    async void Act(int key){
        if(busy||attempted||!confirm.Checked||File.Exists(Record))return;
        busy=true;
        try{
            status.Text="正在复核，请不要切换窗口或输入文字。";
            if(key==8)await Prepare();
            else if(key==9)await Submit();
        }catch(Exception ex){
            expires=0;
            if(!IsDisposed)status.Text=attempted?"点击结果未知，不会再发。":
                (ex is InvalidOperationException?ex.Message:"检查未通过，未发送。请检查北极星和企微窗口。");
        }finally{busy=false;}
    }
    protected override void WndProc(ref Message msg){
        if(msg.Msg==0x312){Act(msg.WParam.ToInt32());return;}
        base.WndProc(ref msg);
    }
    OneShot01(){
        Text="北极星 · B 单条发送测试 01";ClientSize=new Size(440,306);
        BackColor=Color.White;Font=new Font("Microsoft YaHei UI",10);
        StartPosition=FormStartPosition.Manual;Location=new Point(12,40);TopMost=true;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        Controls.Add(new Label{Text=Group+"     /     仅 1 条",ForeColor=Color.Teal,
            Font=new Font(Font.FontFamily,13,FontStyle.Bold),Bounds=new Rectangle(18,16,398,31)});
        Controls.Add(new Label{Text=Marker,BackColor=Color.FromArgb(232,244,245),Padding=new Padding(9),
            Bounds=new Rectangle(18,53,402,43)});
        Controls.Add(new Label{Text="先暂停轮询，打开一群。勾选下方确认后点击企微空输入框。\r\nF8 仅准备草稿。核对无误后，60 秒内按 F9 单次发送。\r\n若出现安全验证或红色感叹号，停止测试。",Bounds=new Rectangle(18,108,402,73)});
        confirm.Text="我已确认 B 为北极星账号，当前是一群且无同名混淆";
        confirm.Bounds=new Rectangle(18,181,407,35);Controls.Add(confirm);
        status.Bounds=new Rectangle(18,224,400,74);status.ForeColor=Color.Teal;Controls.Add(status);
        status.Text="未准备。关闭窗口会解除快捷键，不会清除已有草稿。";
        confirm.CheckedChanged+=(o,e)=>{
            expires=0;
            UnregisterHotKey(Handle,8);UnregisterHotKey(Handle,9);
            if(confirm.Checked){
                if(!RegisterHotKey(Handle,8,0x4000,0x77)||!RegisterHotKey(Handle,9,0x4000,0x78)){
                    confirm.Checked=false;status.Text="快捷键被占用，请退出测试。";return;
                }
                status.Text="请点击一群输入框，按 F8 准备。";
            }else status.Text="快捷键已解除。";
        };
        FormClosed+=(o,e)=>{
            if(worker!=null){try{worker.StandardInput.Close();worker.Dispose();}catch{}}
        };
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==1&&args[0]=="--self-test"){
            string path=Path.Combine(Path.GetTempPath(),"Polaris-"+Guid.NewGuid().ToString("N"));
            try{
                Reserve(path);
                try{Reserve(path);return 1;}catch(IOException){}
                Require(!SameEntry(new byte[32],new byte[]{1,1,1,0,1,1,1,0,1,1,1,0,1,1,1,0,1,1,1,0,1,1,1,0,1,1,1,0,1,1,1,0},8),"draft");
                Require(typeof(OneShot01).Assembly.GetManifestResourceNames().Contains("inspect01.py"),"ocr");
                return 0;
            }finally{File.Delete(path);}
        }
        SetProcessDPIAware();Application.EnableVisualStyles();
        if(args.Length!=0||!IsStationB()||!Directory.Exists(Home)||File.Exists(Record)){
            MessageBox.Show("仅供 B 的员工桌面运行。已尝试过的编号不能重复操作。","北极星");return 2;
        }
        Application.Run(new OneShot01());return 0;
    }
}
