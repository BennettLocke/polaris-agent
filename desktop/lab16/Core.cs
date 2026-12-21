using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

// Separate low-privilege worker. The supervisor cannot supply recipients or message text.
sealed partial class Batch02 : StationDesktop {
    const int OcrTimeout=10000;
    readonly BatchPlan plan=new BatchPlan(Lab.Ledger);
    readonly string engine=Lab.Digest(Application.ExecutablePath);
    readonly Process parent;
    readonly uint tick;
    Process worker;
    int dry=Lab.Dry, target, recoveries;
    string issue="",phase="init";
    readonly Stopwatch recordClock=Stopwatch.StartNew();

    readonly string mode;
    bool seenDrySuccess;
    string checkpoint="";
    string Position(int i,string point){
        return File.ReadAllText(Path.Combine(Lab.Run,"armed"))+"|"+i+"|"+dry+"|"+point;
    }
    void Mark(int i,string point){
        checkpoint=Position(i,point);
        string path=Path.Combine(Lab.Ledger,"route.txt");
        File.WriteAllText(path+".tmp",checkpoint);
        if(File.Exists(path))File.Replace(path+".tmp",path,null);else File.Move(path+".tmp",path);
    }
    void Recover(){
        string path=Path.Combine(Lab.Ledger,"route.txt");
        if(File.Exists(path)){checkpoint=File.ReadAllText(path);return;}
        // Migration from the first worker, before it had durable route checkpoints.
        if(Lab.LegacyDraft(plan))Mark(plan.Step,"typed");
    }
    Batch02(Process p,uint t,string job){parent=p;tick=t;mode=job;}
    void Record(string state){
        phase=state;
        var obj=new Progress16{pid=Lab.ProcessId,at=Lab.Now,verified=plan.Step,pending=plan.Pending,
            phase=state,issue=issue,dry=dry*5,target=target,recoveries=recoveries,events=plan.Events};
        Lab.Put("progress.json",obj);
        Lab.Log("trace",new{at=obj.at,phase,issue,verified=plan.Step,pending=plan.Pending,dry,target,ms=recordClock.ElapsedMilliseconds});
        recordClock.Restart();
    }
    void ShowStep(string state,string ignored){Record(state);}
    void Check(bool focus){
        Require(!parent.HasExited&&File.Exists(Path.Combine(Lab.Run,"armed")),"disarmed");
        Require(bound!=null&&bound.Same()&&GetForegroundWindow()==bound.Handle,"foreground");
        Require(mode=="passive"||InputTick()==tick,"input");
        CheckObserver();
        if(focus)FocusedControl();
    }
    partial void Inspecting(int i,char op){
        Lab.Put("pulse.json",new{at=Lab.Now,pid=Lab.ProcessId,step=i,op=op.ToString(),ocr=worker.Id});
    }
    partial void Evidence(Bitmap main,Bitmap panel,int i,char op,string reason){
        // Store only a test popup or the confirmed test composer / fixed right bubble.
        // No desktop, member list, other chats, clipboard or unknown drafts.
        if(op!='Q'&&op!='D'&&op!='V')return;
        if(new[]{"title","layout","size","draft","not_empty","composer","anchor"}.Contains(reason))return;
        try{
            byte[] image=null;
            if(op=='Q'&&panel!=null){
                using(var ms=new MemoryStream()){
                    panel.Save(ms,ImageFormat.Png);image=ms.ToArray();
                }
            }
            var data=Encoding.UTF8.GetBytes(Lab.Json(new{at=Lab.Now,i,op=op.ToString(),reason,dpi=bound.Dpi,
                w=main.Width,h=main.Height,target,phase,engine,region=image!=null?"query":"none",
                png=image==null?null:Convert.ToBase64String(image)}));
            var folder=new DirectoryInfo(Lab.Run);
            foreach(var f in folder.GetFiles("issue-*.bin").OrderByDescending(x=>x.LastWriteTimeUtc).Skip(39))f.Delete();
            File.WriteAllBytes(Path.Combine(Lab.Run,"issue-"+DateTime.UtcNow.Ticks+".bin"),
                ProtectedData.Protect(data,null,DataProtectionScope.LocalMachine));
        }catch{Lab.Log("trace",new{at=Lab.Now,phase="evidence-failed"});}
    }
    void NewReader(){
        Lab.Terminate(worker);
        worker=LaunchModule(Home,"inspect16.py");
        worker.PriorityClass=ProcessPriorityClass.Normal;
    }
    async Task<Scan> Read(int i,char op,string expected){
        for(int j=0;;j++){
            try{return await ReadOnce(i,op,expected);}
            catch(Exception ex){
                var why=issue;
                if(j>=2||op=='Q'||why.EndsWith("-failed")||why.EndsWith("-existing")||
                    why.EndsWith("-draft")&&op!='D'||why.EndsWith("-not_empty")&&op!='V')throw;
                Check(false);
                if(!(ex is InvalidOperationException)||worker.HasExited||ex.Message.Contains("超时")||
                   ex.Message.Contains("读取器已退出"))NewReader();
                recoveries++;
                Lab.Log("trace",new{at=Lab.Now,phase="read-again",why,i,j});
            }
            await Task.Delay(620);
        }
    }
    async Task ChooseMatch(int i,Scan search){
        var match=await Read(i,'Q',"result");
        Same(search,match);
        Mark(i,"arrived");
        ClickChecked(match,IntPtr.Zero,-1);
    }
    async Task ContinueQuery(int i){
        Record("recheck-query");
        var visible=await Read(i,'K',"query_visible");
        await Task.Delay(500);
        await ChooseMatch(i,visible);
        await Task.Delay(1200);
    }
    async Task Verify(int i){
        Record("checking");
        await Task.Delay(2200);
        var first=await Read(i,'V',"bubble");
        await Task.Delay(1800);
        Same(first,await Read(i,'V',"bubble"));
        plan.Verify(i);
        Record("verified");
        // The supervisor samples every 500 ms. Let it observe the first
        // successful checkpoint before cooldown replaces the status.
        await Task.Delay(680);
    }
    async Task Prepare(int i,bool send){
        Require(send?(mode=="batch"&&i==plan.Step&&!plan.Pending&&i<30):(i>=30&&i<36),"route");
        IntPtr editor;
        Scan focused;
        if(checkpoint==Position(i,"typed")){
            Record("recheck-draft");
            editor=FocusedControl();
            focused=await Read(i,'D',"ready");
            await Task.Delay(480);
        }else{
            if(checkpoint!=Position(i,"arrived")){
                await Navigate(i);
                Mark(i,"arrived");
            }
            Record("target");
            var blank=await Read(i,'E',"blank");
            ClickChecked(blank,IntPtr.Zero,-1);
            await Task.Delay(250);
            editor=FocusedControl();
            focused=await Read(i,'E',"blank");
            Same(blank,focused);
            Record(send?"draft":"dry-draft");
            Mark(i,"typed");
            TypeFixed(i,false,editor);
            await Task.Delay(400);
        }
        var draft=await Read(i,'D',"ready");
        Same(focused,draft);
        if(send){
            Require(mode=="batch"&&i==plan.Step&&!plan.Pending&&i<30,"route");
            ClickChecked(draft,editor,i);
            return;
        }
        // Clear only our own newly typed, verified fixed rehearsal text.
        Require(i>=30&&i<36&&draft.state=="ready","dry-only");
        await EraseDraft(i,editor,draft);
    }
    async Task EraseDraft(int i,IntPtr editor,Scan draft){
        Require((mode=="dry"||mode=="batch")&&plan.Step==30&&!plan.Pending&&
            i==30+dry%6&&i>=30&&i<36&&draft.state=="ready"&&draft.group==BatchPlan.Target(i),"dry-only");
        Check(true);
        Require(editor==FocusedControl(),"editor changed");
        Record("clear");
        foreach(char unused in BatchPlan.Marker(i)){
            Check(false);
            IntPtr result;
            // WXWork consumes VK_BACK at key-down. A WM_CHAR with value 8
            // alone left the complete draft in the custom editor.
            Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x100,new IntPtr(8),
                new IntPtr(0x000e0001),0x22,400,out result)!=IntPtr.Zero,"backspace-down");
            Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x101,new IntPtr(8),
                new IntPtr(unchecked((int)0xc00e0001)),0x22,400,out result)!=IntPtr.Zero,"backspace-up");
        }
        Mark(i,"cleared");
        await Task.Delay(450);
        Same(draft,await Read(i,'E',"blank"));
    }
    async Task CheckCleared(int i){
        Record("recheck-clear");
        try{await Read(i,'E',"blank");return;}
        catch(InvalidOperationException){if(issue!="E-not_empty")throw;}
        var editor=FocusedControl();
        var first=await Read(i,'D',"ready");
        await Task.Delay(480);
        var draft=await Read(i,'D',"ready");
        Same(first,draft);
        await EraseDraft(i,editor,draft);
    }
    void Boundary(){
        if(File.Exists(Path.Combine(Lab.Run,"drain")))throw new OperationCanceledException();
    }
    async Task DryCycle(){
        int i=30+dry%6;
        target=BatchPlan.Target(i);
        Boundary();
        if(checkpoint==Position(i,"cleared")){
            await CheckCleared(i);
        }else await Prepare(i,false);
        Lab.Dry=++dry;
        Record("dry-ok");
        if(!seenDrySuccess){seenDrySuccess=true;await Task.Delay(680);}
    }
    async Task Execute(){
        try{
            var wins=WeWindow.All();
            Require(wins.Count==1,"window");
            bound=wins[0];
            Check(false);
            Require(bound.Dpi==96,"dpi");
            Recover();
            NewReader();
            Record("ready");
            if(mode=="batch"){
                while(plan.Step<30){
                    int i=plan.Step;
                    target=BatchPlan.Target(i);
                    Boundary();
                    if(!plan.Pending){
                        if(plan.Remaining>0)Record("cooldown");
                        while(plan.Remaining>0){
                            Check(false);Boundary();
                            if(recordClock.ElapsedMilliseconds>4500)Record("cooldown");
                            await Task.Delay(350);
                        }
                        await Prepare(i,true);
                    }
                    await Verify(i);
                }
                Record("sent");
            }
            if(mode=="batch"||mode=="dry"){
                Require(plan.Step==30&&!plan.Pending,"queue");
                while(dry<100)await DryCycle();
                Record("complete");
            }else{
                // Passive soak probes. Never click, type or take control of a conversation.
                while(true){
                    Boundary();
                    int i=dry>0?30+(dry-1)%6:32;
                    target=BatchPlan.Target(i);
                    await Read(i,'E',"blank");
                    Record("passive-ok");
                    for(int n=0;n<10;n++){
                        await Task.Delay(1500);
                        Check(false);Boundary();
                    }
                }
            }
        }catch(OperationCanceledException){Record("drained");}
        catch(Exception ex){
            if(String.IsNullOrEmpty(issue)||issue.Length<2)
                issue=ex is InvalidOperationException?ex.Message:ex.GetType().Name;
            if(issue=="input"||issue=="disarmed")issue="interrupted";
            Record("blocked-"+phase);
        }finally{
            Lab.Terminate(worker);
        }
    }
    [STAThread]static int Main(string[] args){
        if(args.Length==1&&args[0]=="--self-test"){
            if(!typeof(Batch02).Assembly.GetManifestResourceNames().Contains("inspect16.py"))return 11;
            if(BatchPlan.Count!=30||BatchPlan.Marker(0)!="北极星发送测试08"||
                BatchPlan.Marker(29)!="北极星发送测试37"||BatchPlan.Marker(30)!="北极星草稿测试88")return 12;
            return BatchPlan.Test();
        }
        if(!IsStationB()||args.Length!=3||!new[]{"batch","dry","passive"}.Contains(args[0]))return 3;
        SetProcessDPIAware();
        using(var p=Process.GetProcessById(int.Parse(args[1]))){
            if(p.SessionId!=Process.GetCurrentProcess().SessionId||
               !String.Equals(p.MainModule.FileName,Path.Combine(Lab.Root,"Lab16.exe"),StringComparison.OrdinalIgnoreCase))return 4;
            bool first;
            using(var gate=new System.Threading.Mutex(true,@"Local\Polaris-Lab16-Desktop",out first)){
                if(!first)return 5;
                Application.EnableVisualStyles();
                using(var core=new Batch02(p,uint.Parse(args[2]),args[0])){
                    var context=new ApplicationContext();
                    var timer=new Timer{Interval=120};
                    timer.Tick+=async delegate{
                        timer.Stop();
                        try{await core.Execute();}finally{context.ExitThread();}
                    };
                    timer.Start();
                    Application.Run(context);
                    timer.Dispose();
                }
            }
        }
        return 0;
    }
}
