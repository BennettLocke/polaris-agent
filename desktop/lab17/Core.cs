using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

sealed partial class Batch02:StationDesktop {
    const int OcrTimeout=15000;
    readonly Process parent;
    readonly uint tick;
    readonly BatchPlan plan=new BatchPlan(Lab.Ledger);
    readonly Arbiter arbiter=new Arbiter();
    readonly Stopwatch runtime=Stopwatch.StartNew();
    readonly string lease=Path.Combine(Lab.Run,"armed");
    readonly string routeFile=Path.Combine(Lab.Ledger,"test17.txt");
    readonly string session;
    Process worker;
    string phase="",issue="",preview="",route="",strategy="";
    int target,current,slot=-1,failures,recoveries;
    Totals totals;
    Scan draft;
    Rectangle header,content;
    byte[] page,heading,draftEntry,draftButton;
    long Now {get{return runtime.ElapsedMilliseconds+1;}}
    sealed class View {
        public string state {get;set;}
        public int group {get;set;}
        public int[] chat {get;set;}
        public int[] title {get;set;}
        public int[] entry {get;set;}
        public string error {get;set;}
        public int unread {get;set;}
        public int revisit {get;set;}
        public int visible {get;set;}
        public string readState {get;set;}
        public int fresh {get;set;}
        public int possible {get;set;}
        public int gap {get;set;}
        public int human {get;set;}
        public int staff {get;set;}
        public int right {get;set;}
        public int mention {get;set;}
        public int timeouts {get;set;}
        public int judge {get;set;}
        public int hold {get;set;}
        public int preview {get;set;}
        public string suggestion {get;set;}
        public int[] echo {get;set;}
    }
    sealed class Totals {
        public int reads {get;set;}
        public int[] visits {get;set;}
        public int[] fresh {get;set;}
        public int[] observed {get;set;}
        public int[] judges {get;set;}
        public int[] humans {get;set;}
        public int[] mentions {get;set;}
        public int[] due {get;set;}
        public int[] previews {get;set;}
        public int[] echo {get;set;}
        public int[] missing {get;set;}
        public int gaps {get;set;}
        public int review {get;set;}
        public int unread {get;set;}
        public int switches {get;set;}
        public int deferrals {get;set;}
        public int changes {get;set;}
        public int rescans {get;set;}
        public int maxOcrMB {get;set;}
        public int cpuTenths {get;set;}
        public long wall {get;set;}
        public Totals(){
            visits=new int[4];fresh=new int[4];observed=new int[4];judges=new int[4];humans=new int[4];
            mentions=new int[4];due=new int[4];previews=new int[4];echo=new int[9];missing=new int[4];
        }
    }
    Batch02(Process p,uint t){
        parent=p;tick=t;session=File.ReadAllText(lease);
        totals=Lab.Get<Totals>(Path.Combine(Lab.Run,"counters.json"))??new Totals();
        if(File.Exists(routeFile))route=File.ReadAllText(routeFile);
    }
    void Record(string status){
        phase=status;
        string hint=(plan.Step==9?"三群监听 · 不再发送":plan.Pending?"仅核对已锁定编号":"收发联调")+"  "+
            (target>0?BatchPlan.Name(target):"核对窗口")+"\r\n"+phase+"  "+issue+"   F10 停止";
        var v=new Progress16{at=Lab.Now,pid=Lab.ProcessId,verified=plan.Step,pending=plan.Pending,
            events=plan.Events,phase=phase,issue=issue,target=target,recoveries=recoveries,
            dry=totals.reads,preview=preview,hint=hint};
        Lab.Put("progress.json",v);
        Lab.Log("trace",new{v.at,v.pid,phase,issue,current,target,slot,strategy,reason=arbiter.reason,
            v.verified,v.pending,reads=totals.reads,remaining=plan.Remaining});
    }
    void Checkpoint(int i,string what){
        route=session+"|"+i+"|"+what;
        File.WriteAllText(routeFile+".tmp",route);
        if(File.Exists(routeFile))File.Replace(routeFile+".tmp",routeFile,null);else File.Move(routeFile+".tmp",routeFile);
    }
    int Saved(string what){
        var a=route.Split('|');int n;
        return a.Length==3&&a[0]==session&&a[2]==what&&int.TryParse(a[1],out n)?n:-1;
    }
    void Check(bool focus){
        Require(!parent.HasExited&&File.Exists(lease)&&File.ReadAllText(lease)==session,"disarmed");
        Require(bound!=null&&bound.Same()&&GetForegroundWindow()==bound.Handle,"foreground");
        Require(InputTick()==tick,"input");
        CheckObserver();
        if(focus)FocusedControl();
    }
    void Boundary(){
        Check(false);
        if(File.Exists(Path.Combine(Lab.Run,"drain")))throw new OperationCanceledException();
    }
    void ShowStep(string state,string text){Record(state);}
    void NewReader(){
        Lab.Terminate(worker);
        worker=LaunchModule(Home,"inspect17.py");
        worker.PriorityClass=ProcessPriorityClass.Normal;
    }
    void Page(Bitmap frame){
        Require(frame!=null&&page!=null&&heading.SequenceEqual(Pixels(frame,header))&&
                page.SequenceEqual(Pixels(frame,content)),"changed");
    }
    void RememberDraft(Bitmap frame,Scan s){
        if(!recovering)Page(frame);
        draft=s;
        draftEntry=Pixels(frame,BoundsOf(s.entry));
        draftButton=Pixels(frame,BoundsOf(s.guard));
    }
    void BeforeSubmit(int i){
        Require(i==slot&&i>=0&&i<9&&target==current&&current==BatchPlan.Target(i)&&
            draft!=null&&draft.group==current&&draft.state=="ready"&&plan.Remaining==0,"scope");
        using(var frame=bound.Paint(3)){
            Page(frame);
            var box=BoundsOf(draft.entry);
            Require(SameEntry(draftEntry,Pixels(frame,box),box.Width)&&
                draftButton.SequenceEqual(Pixels(frame,BoundsOf(draft.guard))),"draft-changed");
        }
        Check(true);
    }
    partial void Inspecting(int i,char op){
        Lab.Put("pulse.json",new{pid=Lab.ProcessId,at=Lab.Now,op=op.ToString(),i,ocr=worker.Id});
    }
    partial void Evidence(Bitmap m,Bitmap panel,int i,char op,string reason){
        Lab.Log("diagnostics",new{at=Lab.Now,phase,i,op=op.ToString(),reason,target,width=m.Width,height=m.Height});
    }
    async Task<Scan> Read(int i,char op,string expected){
        for(int j=0;;j++){
            try{return await ReadOnce(i,op,expected);}
            catch(InvalidOperationException ex){
                if(ex.Message=="changed"||op=='Q'||issue.EndsWith("-failed")||issue.EndsWith("-existing")||
                   issue.EndsWith("-title")||issue.EndsWith("-list")||j>=2||worker.HasExited)throw;
                Check(false);
                if(ex.Message.Contains("超时"))throw;
                totals.rescans++;
            }
            await Task.Delay(450);
        }
    }
    async Task<View> Exchange(Action<BinaryWriter> request,int timeout){
        var proc=worker;
        var task=Task.Run(()=>{
            var writer=new BinaryWriter(proc.StandardInput.BaseStream);
            request(writer);writer.Flush();
            return proc.StandardOutput.ReadLine();
        });
        Require(await Task.WhenAny(task,Task.Delay(timeout))==task,"reader-timeout");
        string line=await task;
        Require(line!=null&&line.Length<12000,"reader-eof");
        var v=json.Deserialize<View>(line);
        Require(v!=null,"reader");
        return v;
    }
    async Task<View> Observe(int expected){
        Check(false);preview="";issue="";Record("read");
        Inspecting(expected,'R');
        using(var frame=bound.Paint(3)){
            Require(frame!=null,"screen");
            byte[] px=Pixels(frame,new Rectangle(Point.Empty,frame.Size));
            var gate=await Exchange(writer=>{
                writer.Write((byte)'R');writer.Write((byte)expected);
                writer.Write(Encoding.ASCII.GetBytes("WCA9"));writer.Write(frame.Width);
                writer.Write(frame.Height);writer.Write(bound.Dpi);writer.Write(px);
            },33000);
            if(gate.state!="pending"){
                issue="R-"+gate.state+(gate.error==null?"":"-"+gate.error);
                throw new InvalidOperationException(issue);
            }
            Require(gate.group>=1&&gate.group<=3&&(expected==0||gate.group==expected),"group");
            header=BoundsOf(gate.title);content=BoundsOf(gate.chat);
            heading=Pixels(frame,header);page=Pixels(frame,content);
            Check(false);
            var entry=BoundsOf(gate.entry);
            bool stable=false;
            try{
                using(var now=bound.Paint(3)){
                    Page(now);
                    Require(SameEntry(Pixels(frame,entry),Pixels(now,entry),entry.Width),"changed");
                }
                Check(false);stable=true;
            }finally{
                if(!stable){
                    worker.StandardInput.BaseStream.WriteByte((byte)'N');
                    worker.StandardInput.BaseStream.Flush();
                }
            }
            var v=await Exchange(w=>w.Write((byte)'Y'),6500);
            Require(v.state=="observed"&&v.group==gate.group,"storage-"+v.error);
            current=target=v.group;
            if(v.readState=="checking"){Record("confirm");return v;}
            totals.reads++;totals.visits[current]++;totals.fresh[current]+=v.fresh;
            totals.observed[current]=v.visible;totals.humans[current]=v.human;
            totals.judges[current]=v.judge;totals.mentions[current]=v.mention;
            totals.due[current]=v.timeouts;totals.previews[current]=v.preview;
            totals.gaps+=v.gap;totals.review+=v.possible;
            foreach(int n in v.echo??new int[0])if(n>=38&&n<=46&&BatchPlan.Target(n-38)==current)
                totals.echo[n-38]=1;
            if(arbiter.Seen(current,Now,v.human,v.judge,v.fresh))totals.changes++;
            if(v.hold!=0||v.readState=="gap"||v.readState=="shift")
                arbiter.until[current]=Math.Max(arbiter.until[current],Now+12000);
            worker.Refresh();
            totals.maxOcrMB=Math.Max(totals.maxOcrMB,(int)(worker.WorkingSet64/1048576));
            totals.cpuTenths=(int)(worker.TotalProcessorTime.TotalSeconds*10);
            totals.wall=Now;
            if(v.preview==2)preview=Lab.Seal(v.suggestion);
            Lab.Put("counters.json",totals);
            Lab.Log("reads",new{at=Lab.Now,current,v.readState,v.visible,v.fresh,v.possible,v.gap,v.human,
                v.mention,v.unread,v.judge,v.hold,v.preview,v.echo,cpu=totals.cpuTenths,ms=Now,
                ocrMB=worker.WorkingSet64/1048576,coreMB=Process.GetCurrentProcess().WorkingSet64/1048576});
            Record("listening");
            return v;
        }
    }
    async Task<View> Stable(int expected){
        for(int n=0;n<3;n++){
            var v=await Observe(expected);
            if(v.readState!="checking")return v;
            await Task.Delay(450);
        }
        throw new InvalidOperationException("unstable");
    }
    async Task Switch(int g,bool search){
        if(current==g)return;
        Boundary();
        preview="";target=g;
        int i=BatchPlan.Route(current,g,search);
        strategy=search?"search":"list";
        bool fallback=false;
        try{
            await Navigate(i);
        }catch(InvalidOperationException){
            if(issue!="L-list"||!search&&slot<0)throw;
            fallback=true;
        }
        if(fallback){
            totals.missing[g]++;
            i=BatchPlan.Route(current,g,true);
            strategy="fallback-search";issue="";
            await Navigate(i);
        }
        totals.switches++;
    }
    async Task Verify(int i){
        slot=i;target=BatchPlan.Target(i);
        Record("checking");
        await Task.Delay(2200);
        var first=await Read(i,'V',"bubble");
        await Task.Delay(1600);
        Same(first,await Read(i,'V',"bubble"));
        plan.Verify(i);
        Checkpoint(i,"done");issue="";Record("verified");
        await Task.Delay(700);
    }
    async Task SendSlot(int i){
        Boundary();
        Require(!plan.Pending&&i==slot&&current==BatchPlan.Target(i)&&!plan.Done(i)&&plan.Remaining==0,"slot");
        Record("draft");
        var blank=await Read(i,'E',"blank");
        ClickChecked(blank,IntPtr.Zero,-1);
        await Task.Delay(250);
        var editor=FocusedControl();
        var focused=await Read(i,'E',"blank");
        Same(blank,focused);
        using(var now=bound.Paint(3))Page(now);
        Checkpoint(i,"typed");
        TypeFixed(i,false,editor);
        await Task.Delay(400);
        var ready=await Read(i,'D',"ready");
        Same(focused,ready);
        ClickChecked(ready,editor,i);
        await Verify(i);
    }
    async Task<string> DraftState(int i){
        Check(true);Inspecting(i,'T');
        using(var frame=bound.Paint(3)){
            Require(frame!=null,"screen");
            byte[] px=Pixels(frame,new Rectangle(Point.Empty,frame.Size));
            var result=await Exchange(writer=>{
                writer.Write((byte)'T');writer.Write((byte)i);
                writer.Write(Encoding.ASCII.GetBytes("WCA9"));writer.Write(frame.Width);
                writer.Write(frame.Height);writer.Write(bound.Dpi);writer.Write(px);
            },15000);
            Check(true);
            Lab.Log("diagnostics",new{at=Lab.Now,phase,i,op="T",reason=result.state,target});
            return result.state;
        }
    }
    sealed class RecoveryEvent {
        public string phase{get;set;}
        public string op{get;set;}
        public string reason{get;set;}
        public string kind{get;set;}
        public string session{get;set;}
        public string at{get;set;}
        public int i{get;set;}
        public int target{get;set;}
    }
    bool HasEraseProof(int i){
        // E after draft-check can report a residual only following two D matches
        // and an erase of the exact typed marker. Reject subsequent user activity.
        if(Saved("typed")!=i||plan.Pending||plan.Done(i))return false;
        var diag=Path.Combine(Lab.Run,"diagnostics.jsonl");
        if(!File.Exists(diag))return false;
        var proof=File.ReadLines(diag).Reverse().Take(32).Select(x=>json.Deserialize<RecoveryEvent>(x))
            .FirstOrDefault(x=>x.op=="E"&&x.i==i&&x.target==target&&x.phase=="draft-check"&&x.reason=="draft");
        if(proof==null)return false;
        var at=DateTimeOffset.Parse(proof.at);
        var age=DateTimeOffset.Now-at;
        if(age.TotalSeconds<0||age.TotalMinutes>20)return false;
        var events=File.ReadLines(Path.Combine(Lab.Run,"manager.jsonl"))
            .Select(x=>json.Deserialize<RecoveryEvent>(x)).Where(x=>x.session==session).ToList();
        return events.Any(x=>x.kind=="launch"&&DateTimeOffset.Parse(x.at)<at)
            &&!events.Any(x=>(x.kind=="input"||x.kind=="stop")&&DateTimeOffset.Parse(x.at)>=at);
    }
    void EditKey(IntPtr editor,int key,int scan){
        Check(true);
        Require(editor==FocusedControl(),"editor");
        IntPtr r;
        Require(SendMessageTimeout(editor,0x100,new IntPtr(key),new IntPtr(scan),0x22,400,out r)!=IntPtr.Zero,"key-down");
        Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x101,new IntPtr(key),
            new IntPtr(unchecked((int)0xc0000000)|scan),0x22,400,out r)!=IntPtr.Zero,"key-up");
    }
    async Task RecoverDraft(int i){
        // Interrupted before reservation. Never send or replace a surviving draft.
        // Clear only our own verified text on the same focused input control.
        Require(i>=0&&i<9&&!plan.Pending&&!plan.Done(i),"uncertain");
        slot=i;target=BatchPlan.Target(i);Record("draft-check");
        var editor=FocusedControl();
        recovering=true;
        try{
            var status=await DraftState(i);
            if(status=="empty"){
                var blank=await Read(i,'E',"blank");
                await Task.Delay(480);
                Same(blank,await Read(i,'E',"blank"));
                Checkpoint(i,"cleared");return;
            }
            if(status=="suffix-1"){
                Require(HasEraseProof(i),"residual-unproven");
                await Task.Delay(450);
                Require(await DraftState(i)==status,"residual-changed");
                EditKey(editor,35,0x014f0001);
                EditKey(editor,39,0x014d0001);
                await Task.Delay(400);
                Require(await DraftState(i)==status&&HasEraseProof(i),"residual-changed");
                EditKey(editor,8,0x000e0001);
            }else{
                Require(status=="ready","residual-"+status);
                var a=await Read(i,'D',"ready");
                await Task.Delay(550);
                Same(a,await Read(i,'D',"ready"));
                EditKey(editor,35,0x014f0001);
                await Task.Delay(300);
                Same(a,await Read(i,'D',"ready"));
                foreach(var unused in BatchPlan.Marker(i))EditKey(editor,8,0x000e0001);
            }
            await Task.Delay(460);
            await Read(i,'E',"blank");Checkpoint(i,"cleared");
            arbiter.until[target]=Now+15000;totals.changes++;
        }finally{recovering=false;}
    }
    bool recovering;
    async Task SearchCheckpoint(int i){
        target=BatchPlan.Target(i);Record("search-check");
        var k=await Read(i,'K',"query_visible");
        var result=await Read(i,'Q',"result");
        Same(k,result);ClickChecked(result,IntPtr.Zero,-1);
        Checkpoint(i,"moved");
        await Task.Delay(1200);
    }
    async Task Run(){
        try{
            var wins=WeWindow.All();
            Require(wins.Count==1,"window");
            bound=wins[0];Check(false);
            Require(bound.Dpi==96,"dpi");
            NewReader();Record("ready");
            if(plan.Pending)await Verify(plan.Locked);
            else if(Saved("typed")>=0)await RecoverDraft(Saved("typed"));
            else if(Saved("search")>=0)await SearchCheckpoint(Saved("search"));
            while(true){
                Boundary();slot=-1;strategy="";target=current;
                bool recover=false,wait=false;
                try{
                    var v=await Stable(0);
                    int g=arbiter.Pick(current,v.unread,v.revisit,Now,plan);
                    slot=arbiter.job;
                    if(arbiter.reason=="unread")totals.unread++;
                    if(slot<0)await Task.Delay(plan.Step==9?6200:2300);
                    Boundary();
                    if(g!=current){
                        await Switch(g,Arbiter.NeedsSearch(slot));
                        v=await Stable(g);
                    }else if(slot>=0){
                        strategy="current";
                        v=await Stable(g);
                    }
                    if(slot>=0&&arbiter.until[g]<=Now&&v.hold==0){
                        await SendSlot(slot);
                        await Stable(g);
                    }
                    failures=0;
                    await Task.Delay(850);
                }catch(InvalidOperationException ex){
                    if(plan.Pending)throw;
                    string why=String.IsNullOrEmpty(issue)?ex.Message:issue;
                    Check(false);
                    if(Saved("typed")>=0){
                        if(ex.Message!="changed")throw;
                        recover=true;
                    }
                    if(Saved("search")>=0||why=="R-busy"||why=="R-archive"||
                        why.EndsWith("-existing")||why.EndsWith("-failed"))throw;
                    issue=why;
                    if(++failures>5)throw;
                    if(target>0)arbiter.Defer(target,Now);
                    totals.deferrals++;Record("defer");
                    if(worker.HasExited||why.Contains("timeout")||why=="R-reader"||ex.Message.Contains("超时")){
                        NewReader();recoveries++;
                    }
                    wait=true;
                }
                if(recover)await RecoverDraft(Saved("typed"));
                if(wait)await Task.Delay(1800);
            }
        }catch(OperationCanceledException){Record("drained");}
        catch(Exception ex){
            if(String.IsNullOrEmpty(issue)||issue.Length<2)
                issue=ex is InvalidOperationException?ex.Message:ex.GetType().Name;
            preview="";Record("blocked-"+phase);
        }finally{Lab.Terminate(worker);}
    }
    [STAThread]static int Main(string[] args){
        if(args.Length==1&&args[0]=="--self-test"){
            if(!typeof(Batch02).Assembly.GetManifestResourceNames().Contains("inspect17.py"))return 30;
            int r=BatchPlan.Test();return r==0?Arbiter.Test():r;
        }
        if(!IsStationB()||args.Length!=3||args[0]!="integration")return 3;
        SetProcessDPIAware();
        using(var p=Process.GetProcessById(int.Parse(args[1]))){
            if(p.SessionId!=Process.GetCurrentProcess().SessionId||
               !String.Equals(p.MainModule.FileName,Path.Combine(Lab.Root,"Lab17.exe"),StringComparison.OrdinalIgnoreCase))return 4;
            bool first;
            using(var gate=new System.Threading.Mutex(true,@"Local\Polaris-Lab16-Desktop",out first)){
                if(!first)return 5;
                Application.EnableVisualStyles();
                using(var core=new Batch02(p,uint.Parse(args[2]))){
                    var context=new ApplicationContext();
                    var timer=new Timer{Interval=120};
                    timer.Tick+=async delegate{
                        timer.Stop();
                        try{await core.Run();}finally{context.ExitThread();}
                    };
                    timer.Start();Application.Run(context);timer.Dispose();
                }
            }
        }
        return 0;
    }
}
