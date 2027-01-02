using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Windows.Forms;

sealed partial class Observer : StationDesktop {
#if LAB22
    IntPtr selectedFocus;
    string selectedTicket;
    bool SelectionLive(){
        if(selectedTicket==null||!Front())return false;
        try{return selectedFocus==FocusedControl();}catch(InvalidOperationException){return false;}
    }
    const string Manager="Lab19.exe",Module="flow22.py",ModeLabel="北极星 0.29 · 值班按网站规则执行";
#elif LAB21
    const string Manager="Lab19.exe",Module="flow21.py",ModeLabel="云知识库 0.21.1 · 三群自动回复";
#elif LAB19
    const string Manager="Lab19.exe",Module="flow19.py",ModeLabel="三群自动回复";
#else
    const string Manager="Lab18.exe",Module="flow18.py",ModeLabel="三群只读轮询中";
#endif
    [DllImport("user32.dll")]static extern short GetAsyncKeyState(int n);
    static readonly string Self=Application.ExecutablePath;
#if UNIFIED
    static string Modules {get{return Service28.Modules;}}
    bool delivering;
    Process reception;
    bool receptionStopped;
    volatile string receptionError;

    void CaptureReceptionError(object sender,DataReceivedEventArgs args){
        if(String.IsNullOrWhiteSpace(args.Data))return;
        // Never persist traceback paths, exception messages, credentials or chat text.
        string kind=args.Data.Split(new[]{':'},2)[0];
        switch(kind){
            case "FileNotFoundError":case "PermissionError":case "OSError":
            case "OperationalError":case "DatabaseError":case "JSONDecodeError":
            case "ModuleNotFoundError":case "ImportError":case "UnicodeDecodeError":
            case "ValueError":case "TypeError":case "RuntimeError":case "KeyError":
            case "TimeoutExpired":case "CalledProcessError":
                receptionError=kind;break;
            default:if(receptionError==null)receptionError="stderr";break;
        }
    }
    readonly string signalName=@"Local\PolarisB_QN_"+Guid.NewGuid().ToString("N");

    // Called only between completed WeCom transactions. No UI work can run
    // until this synchronous lease owner has released the layout/popup gate.
    bool ReceptionTurn(){
        if(receptionStopped||!File.Exists(Path.Combine(Lab.Run,"qianniu.json")))return false;
        bool sampled=false;
        string pauseReason=null;
        try{
            HostLease.Try(()=>{
                Safe();
                using(var signal=new System.Threading.EventWaitHandle(false,
                    System.Threading.EventResetMode.ManualReset,signalName)){
                    if(reception==null){
                        Require(Valid(),"bundle");
                        var info=new ProcessStartInfo(Path.GetFullPath(Path.Combine(Home,@"..\runtime\python.exe")),
                            "-I -B -X utf8 \""+Path.Combine(Modules,"reception.py")+"\" \""+Lab.Run+"\""){
                            WorkingDirectory=Home,CreateNoWindow=true,UseShellExecute=false,
                            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true};
                        info.EnvironmentVariables["POLARIS_RECEPTION_LEASE"]=signalName;
                        reception=Process.Start(info);
                        reception.ErrorDataReceived+=CaptureReceptionError;
                        reception.BeginErrorReadLine();
                    }
                    signal.Set();
                    try{
                        reception.StandardInput.WriteLine("tick");
                        reception.StandardInput.Flush();
                        var result=reception.StandardOutput.ReadLineAsync();
                        var watch=Stopwatch.StartNew();
                        while(!result.Wait(100)){
                            Safe();
                            if(watch.ElapsedMilliseconds>30000)throw new TimeoutException();
                        }
                        sampled=true;
                        if(result.Result!="done"){
                            receptionStopped=true;
                            pauseReason=result.Result=="halted"?"halted":result.Result==null?"eof":"protocol";
                        }
                    }finally{signal.Reset();}
                }
            });
        }catch(OperationCanceledException){
            Lab.Terminate(reception);reception=null;
            throw;
        }catch(Exception ex){
            receptionStopped=true;
            pauseReason=ex.GetType().Name;
        }
        if(receptionStopped){
            int? exitCode=null;
            if(reception!=null && reception.WaitForExit(250)){
                reception.WaitForExit(); // drain asynchronous stderr before disposal
                exitCode=reception.ExitCode;
            }
            Lab.Terminate(reception);reception=null;
            Lab.Log("trace",new{at=DateTime.UtcNow.ToString("o"),action="qianniu_paused",
                reason=pauseReason,exitCode,stderr=receptionError});
        }
        return sampled;
    }
#else
    static string Modules {get{return Path.Combine(Path.GetDirectoryName(Self),Path.GetFileNameWithoutExtension(Self));}}
#endif
    readonly Process parent;
    readonly InputGuard guard=new InputGuard();
    readonly PreviewWait wait=new PreviewWait();
    readonly Schedule schedule=new Schedule();
    readonly Stopwatch clock=Stopwatch.StartNew();
    readonly string lease=Path.Combine(Lab.Run,"armed");
    readonly string session;
    Process reader;
    Totals totals;
    long Now{get{return clock.ElapsedMilliseconds+1;}}
    string phase="",preview="";
    int active,expected,retries;
    bool hold=true,reportedHold;
    Rectangle head,chat,entry;
    byte[] title,body,blank;
    sealed class Frame {
        public string state,error,readState,sku,suggestion;
#if LAB19
        public string ticket,reply,vCode;
#if LAB22
        public int rows,candidate,sweep,rescue,ambiguous,independent;
        public int layoutMask=-1;
        public bool retryClear;
        public string query,finger;
#endif
        public int own;
#if LAB21
        public string kbId,kbHash;
        public int kbRev;
#endif
#endif
        public int[] chat,title,entry,guard;
        public int group,dest,x,y,visible,unread,revisit,judge,mention,timeouts,fresh,human,staff,right;
        public int possible,gap,openGaps,remaining,resumeFresh,rescanned,scan,home,moved,advanced,uncertain,backfill;
        public int badgeCheck,preview,withdrawn,stock,source,latency,context,retry;
    }
    sealed class Room {
        public int visits,fresh,staff,right,mention,due,judge,remaining,openGaps,review,preview,source,stock,latency;
        public int context,retry,withdrawn,visible,badgeCheck;
        public string at,sku;
    }
    sealed class Totals {
        public Room[] rooms=new[]{new Room(),new Room(),new Room(),new Room()};
        public int reads,switches,priority,defers,holds,smallMoves,resumeFresh,rescanned,backfill,returns;
        public int retries,discards,scans,readerMB,coreMB;
    }
    Observer(Process owner){
        parent=owner;session=File.ReadAllText(lease);
        totals=Lab.Get<Totals>(Path.Combine(Lab.Run,"counters.json"))??new Totals();
    }
    static bool Valid(){
        return Bundle.Names.Length>0&&Bundle.Names.Select((n,i)=>Lab.Digest(Path.Combine(Modules,n))==Bundle.Hashes[i]).All(b=>b);
    }
#if LAB22
    const int LastRoom=204;
#else
    const int LastRoom=3;
#endif
    static string GroupName(int g){return g==4&&LastRoom>=4?"北极星通知中心":g>4?"已登记群聊":g<1||g>3?"等待测试群":"北极星测试群"+(g==1?"":g.ToString());}
    void Update(string state,string note,string issue="",int observed=0){
        phase=state;
        var p=new Progress16{pid=Lab.ProcessId,at=Lab.Now,phase=state,issue=issue,target=observed>0?observed:active,dry=totals.reads,
            recoveries=totals.returns,events=new string[0],hint=GroupName(active)+"  ·  "+note+"\r\n"+
            (hold?"暂缓切群，保留读群进度":ModeLabel)+"    F10 停止",preview=preview};
#if LAB22
        p.layoutMask=layoutMask;
        p.composerFailures=breaker.attempts-(checkingRescue?1:0);
        p.composerTripped=breaker.Open&&!checkingRescue;
#endif
        Lab.Put("progress.json",p);
        Lab.Log("trace",new{p.at,p.pid,phase,p.issue,active,expected,hold,reads=totals.reads});
    }
    void Safe(){
        if(parent.HasExited||!File.Exists(lease)||File.ReadAllText(lease)!=session)
            throw new OperationCanceledException();
#if UNIFIED
        if(delivering)return;
#endif
        if(File.Exists(Path.Combine(Lab.Run,"drain")))throw new OperationCanceledException();
    }
    bool Front(){
        return bound!=null&&WeWindow.Unlocked()&&bound.Same()&&GetForegroundWindow()==bound.Handle;
    }
    bool Quiet(){
        Safe();
        bool buttons=new[]{1,2,4,16,17,18,91,92}.Any(k=>GetAsyncKeyState(k)<0);
#if LAB22
        if(!buttons&&guard.Moved(Cursor.Position))
            buttons=Enumerable.Range(1,254).Any(k=>GetAsyncKeyState(k)<0);
#endif
        int count=guard.holds,small=guard.smallMoves;
        bool ok=guard.Sample(Lab.Tick(),Cursor.Position,buttons,Front(),Now);
        if(guard.holds>count&&guard.reason!="startup"){
            reportedHold=true;totals.holds++;
            Lab.Log("input",new{at=Lab.Now,action="hold",guard.reason,active});
        }
        if(guard.smallMoves>small)totals.smallMoves++;
        if(ok&&hold&&reportedHold)Lab.Log("input",new{at=Lab.Now,action="resume",guard.reason,active});
        if(ok)reportedHold=false;
        hold=!ok;
        return ok;
    }
    void Launch(){
        Lab.Terminate(reader);
        Require(Valid(),"bundle");
        var info=new ProcessStartInfo(Path.GetFullPath(Path.Combine(Home,@"..\runtime\python.exe")),
            "-I -B -X utf8 \""+Path.Combine(Modules,Module)+"\""){
            WorkingDirectory=Home,CreateNoWindow=true,UseShellExecute=false,
            RedirectStandardInput=true,RedirectStandardOutput=true,WindowStyle=ProcessWindowStyle.Hidden};
        reader=Process.Start(info);
    }
    static async Task<string> ReadWithDeadline(Task<string> read,Task deadline,Action discard){
        if(await Task.WhenAny(read,deadline)==read)return await read;
        discard();
        ObserveDiscarded(read);
        throw new InvalidOperationException("reader-timeout");
    }
    static async void ObserveDiscarded(Task<string> read){
        try{await read;}catch(Exception){}
    }
    async Task<Frame> Call(char op,int g,int dest,Bitmap b,bool returning=false,Bitmap panel=null){
        if(reader==null)Launch();
        var p=reader;
        int width=b==null?0:b.Width,height=b==null?0:b.Height;
        var raw=b==null?null:Pixels(b,new Rectangle(Point.Empty,b.Size));
        var overlay=panel==null?null:Pixels(panel,new Rectangle(Point.Empty,panel.Size));
        var task=Task.Run(()=>{
            var output=new BinaryWriter(p.StandardInput.BaseStream);
            output.Write((byte)op);
            if(op=='X'||op=='G'||op=='U'||op=='J'){
                output.Write((byte)g);output.Write((byte)dest);
            }else if(raw!=null){
                output.Write((byte)g);output.Write((byte)dest);
                string kind=op=='B'?(returning?"WCD":"WCU")+g:"WCA9";
                output.Write(Encoding.ASCII.GetBytes(kind));
                output.Write(width);output.Write(height);output.Write(96);output.Write(raw);
                if(overlay!=null){
                    output.Write(Encoding.ASCII.GetBytes("WCA9"));
                    output.Write(panel.Width);output.Write(panel.Height);output.Write(96);output.Write(overlay);
                }
            }
            output.Flush();
            return op=='N'?"{}":p.StandardOutput.ReadLine();
        });
        string line=await ReadWithDeadline(task,Task.Delay(35000),()=>{
            // A late result belongs only to p. The next Call starts a fresh reader.
            reader=null;
            Lab.Terminate(p);
        });
        Require(line!=null&&line.Length<16000,"reader-eof");
        var v=json.Deserialize<Frame>(line);
        Require(v!=null&&v.state!="error","reader-"+(v==null?"empty":v.error));
        return v;
    }
#if LAB22
    async Task ReportFault(int code,int room=0){
        if(reader==null||reader.HasExited)return;
        try{await Call('X',room>0?room:active,code,null);}catch{}
    }
#endif
    bool Same(Bitmap now,bool compareChat=true){
        return now!=null&&title.SequenceEqual(Pixels(now,head))&&
            (!compareChat||body.SequenceEqual(Pixels(now,chat)))&&SameEntry(blank,Pixels(now,entry),entry.Width);
    }
    void Save(Frame v){
        int g=v.group;active=g;expected=0;
#if LAB22
        if(g>4){
            totals.reads++;preview="";
            Update("listening",v.sweep==0&&v.dest==0&&String.IsNullOrEmpty(v.ticket)?"待机 · 监看红点和当前会话":"正在核对群任务");
            return;
        }
        if(g==4){
            totals.reads++;preview="";
            Update("listening","内部群 · 监看红点和通知任务");
            return;
        }
#endif
        schedule.Seen(g,Now);
        var q=totals.rooms[g];
        q.at=Lab.Now;q.visits++;q.badgeCheck=v.badgeCheck;q.fresh+=v.fresh;q.review+=v.possible;
        q.staff=v.staff;q.right=v.right;q.mention=v.mention;q.due=v.timeouts;
        q.judge=v.judge;q.remaining=v.remaining;q.openGaps=v.openGaps;
        q.preview=v.preview;q.source=v.source;q.stock=v.stock;q.sku=v.sku;
        q.latency=v.latency;q.context=v.context;q.retry=v.retry;q.withdrawn=v.withdrawn;q.visible=v.visible;
        totals.reads++;totals.resumeFresh+=v.resumeFresh;totals.rescanned+=v.rescanned;
        reader.Refresh();totals.readerMB=(int)(reader.WorkingSet64/1048576);
        totals.coreMB=(int)(Process.GetCurrentProcess().WorkingSet64/1048576);
        Lab.Put("counters.json",totals);
        Lab.Log("reads",new{q.at,g,q.visits,v.fresh,v.human,v.staff,v.right,v.mention,v.timeouts,
            v.badgeCheck,v.judge,v.preview,v.sku,
#if LAB19
            v.own,
#if LAB21
            v.kbId,v.kbRev,
#endif
#endif
            v.stock,v.source,v.latency,v.context,v.withdrawn,v.retry,
            v.readState,v.openGaps,v.rescanned,v.resumeFresh,v.possible,v.visible,hold,totals.coreMB,totals.readerMB});
        preview=v.preview==2?Lab.Seal(v.suggestion):"";
        string[] labels={"静默","等待人工 "+v.remaining+" 秒","群内提及","接待超时","人工已接手","待核对","待回访","转人工"};
        string[] replies={"","正在查询与生成","仅预演","预演服务异常","需人工核实","已过期"};
#if LAB19
#if LAB21
        if(v.source==4 && v.preview==2){Update("listening","云知识库 0.21.1 · 已匹配标准话术");return;}
#endif
#if LAB22
        if(v.own==1){Update("listening","本机通知已回读");return;}
#else
        if(v.own==1){Update("listening","本机自动回复已回读");return;}
#endif
#endif
        Update("listening",v.badgeCheck==3?"有未读标记，复读未确认新增":labels[v.judge]+"  "+(v.withdrawn==1?"建议已撤销":replies[v.preview]));
    }
    async Task<Frame> Observe(){
        Safe();Quiet();
#if LAB22
        if(await ObserveBreaker()||CorrectForegroundBounds())return null;
#endif
        using(var frame=bound.Paint(3)){
            Require(frame!=null,"screen");
            int live=0;
#if LAB22
            if(SelectionLive()&&Quiet())live=1;
            else selectedTicket=null;
#endif
            var gate=await Call('R',expected,live,frame);
#if LAB22
            layoutMask=gate.layoutMask;
            checkingRescue=false;
            ResetComposer(gate);
            if(gate.state=="layout"){
                if(++missingSamples>=3)RescueComposer(gate);
                Update("standby","未识别企微布局，正在只读复采","layout");
                return null;
            }
            missingSamples=0;
            if(gate.state!="composer_not_visible")missingRoom=0;
            if(gate.state=="editor"){
                if(bouncingEditor)return null;
                Update("standby","检测到输入框非空，准备清理","busy",gate.group);
                await ResolveEditor(gate,frame,6);
                preview="";
                return null;
            }
            if(gate.state!="pending"&&gate.state!="title_wait")selectedTicket=null;
            if(gate.state=="title_wait"){
                Update("switch","等待目标群标题切换");return null;
            }
            if(gate.state=="navigate"||gate.state=="navigation_idle"){
                selectedTicket=null;
                preview="";expected=active=0;
                if(gate.state=="navigation_idle"){
                    Update("navigation_idle","等待任务，收到后定位目标群");
                }else if(!bouncingEditor&&Quiet()){
                    head=BoundsOf(gate.title);
                    title=Pixels(frame,head);
                    await SearchRoom(gate.dest,gate.query,true);
                }
                return null;
            }
            if(gate.state=="composer_not_visible"){
                // Known title + sidebar isolates a missing editor to this job.
                if(gate.rescue==1&&gate.dest>0){
                    if(missingRoom==gate.dest){await ReportFault(2,gate.dest);missingRoom=0;}
                    else missingRoom=gate.dest;
                }
                Update("standby","底部输入框缺失或被遮挡，请切回可发言群并清除遮挡","composer_not_visible");
                preview="";
                return null;
            }
            if(gate.state=="return_center"){
                CheckObserver();CheckNow();
                var zone=BoundsOf(gate.guard);
                var point=new Point(gate.x,gate.y);
                var field=BoundsOf(gate.entry);
                var header=BoundsOf(gate.title);
                var pane=BoundsOf(gate.chat);
                Require(expected==0&&gate.dest==4&&zone.Left==100&&zone.Top>=66&&
                    zone.Right<pane.Left&&zone.Height>=26&&zone.Height<=40&&
                    zone.Contains(point)&&point.X==150,"center-row");
                using(var fresh=bound.Paint(3)){
                    Require(fresh!=null&&Pixels(frame,zone).SequenceEqual(Pixels(fresh,zone))&&
                        Pixels(frame,header).SequenceEqual(Pixels(fresh,header))&&
                        SameEntry(Pixels(frame,field),Pixels(fresh,field),field.Width),"center-changed");
                }
                CheckNow();
                if(Hit(point,0,pane.Left)){
                    expected=4;totals.switches++;preview="";
                    Update("switch","核对通知中心，恢复未读监控");
                }
                return null;
            }
#endif
            if(gate.state!="pending"){
                if(gate.state=="title")expected=0;
                preview="";
                Update("standby",gate.state=="busy"?"检测到输入框非空，准备清理":gate.state=="composer_not_visible"?"未检测到输入框，准备自动恢复":gate.state=="title"?"当前会话未确认，请切回通知中心或已确认群":"等待聊天画面稳定",gate.state,gate.group);
                return null;
            }
            Require(gate.group>=1&&gate.group<=LastRoom&&(expected==0||expected==gate.group),"group");
            head=BoundsOf(gate.title);chat=BoundsOf(gate.chat);entry=BoundsOf(gate.entry);
            title=Pixels(frame,head);body=Pixels(frame,chat);blank=Pixels(frame,entry);
            bool ok=false;
            bool compareChat=true;
#if LAB22
            compareChat=gate.independent!=1;
#endif
            if(Front())using(var now=bound.Paint(3))ok=Same(now,compareChat)&&Front();
            if(!ok){
                await Call('N',0,0,null);totals.discards++;preview="";
#if LAB22
                if(live==1&&gate.independent==1)await ReportFault(16,gate.group);
                selectedTicket=null;
#endif
                Update("confirm","画面变化，重新取样");return null;
            }
            var v=await Call('Y',0,0,null);
            Require(v.state=="observed"&&v.group==gate.group,"commit");
#if LAB22
            if(!String.IsNullOrEmpty(v.ticket)&&(v.ticket!=selectedTicket||!SelectionLive())){
                selectedTicket=null;
                await ReportFault(5,v.group);
                return null;
            }
#endif
            if(v.readState=="checking"){
                active=v.group;preview="";Update("confirm",v.badgeCheck==2?"未读与新增不符，再读一次":"复核新增或变动");return null;
            }
#if LAB22
            if(String.IsNullOrEmpty(v.ticket))selectedTicket=null;
#endif
            Quiet();Save(v);
            return v;
        }
    }
    bool Hit(Point local,int delta,int listRight=0){
        if(!Quiet()||!Front())return false;
        var pt=local;
        if(!ClientToScreen(bound.Handle,ref pt))return false;
        var hwnd=WindowFromPoint(pt);
        uint pid;IntPtr result;
        if(hwnd==IntPtr.Zero||GetAncestor(hwnd,2)!=bound.Handle||GetWindowThreadProcessId(hwnd,out pid)==0||
            pid!=bound.Pid||!Quiet()||!Front()||WindowFromPoint(pt)!=hwnd)return false;
        if(delta!=0){
            if(!chat.Contains(local)||Math.Abs(delta)!=360)return false;
            return SendMessageTimeout(hwnd,0x020A,new IntPtr(delta<<16),new IntPtr((pt.Y<<16)|(pt.X&65535)),
                0x22,450,out result)!=IntPtr.Zero;
        }
        if(local.X>=(listRight>0?listRight:chat.Left)-3||local.Y<70||local.X<110||!ScreenToClient(hwnd,ref pt)||pt.X<0||pt.Y<0)return false;
        var pos=new IntPtr((pt.Y<<16)|(pt.X&65535));
        var down=SendMessageTimeout(hwnd,0x201,new IntPtr(1),pos,0x22,400,out result);
        var up=SendMessageTimeout(hwnd,0x202,IntPtr.Zero,pos,0x22,400,out result);
        return down!=IntPtr.Zero&&up!=IntPtr.Zero;
    }
    async Task MoveToRoom(int g){
        if(g<1||g>3||g==active||!Quiet())return;
        CheckObserver();
        using(var b=bound.Paint(3)){
            if(!Same(b))return;
            var label=await Call('L',active,g,b);
            if(label.state!="label"||label.dest!=g||label.group!=active){
                schedule.Skip(g,Now);totals.defers++;Update("defer","未找到唯一群名，暂缓切换");return;
            }
            var band=BoundsOf(label.guard);
            var pt=new Point(label.x,label.y);
            Require(band.Contains(pt)&&band.Right<=chat.Left&&band.Top>=64&&band.Height<=30,"label");
            if(!Quiet())return;
            using(var fresh=bound.Paint(3)){
                if(!Same(fresh)||!Pixels(b,band).SequenceEqual(Pixels(fresh,band)))return;
                CheckObserver();
                if(!Hit(pt,0))return;
            }
            expected=g;totals.switches++;
            if(schedule.why=="unread")totals.priority++;
            preview="";Update("switch","核对目标测试群");
        }
        await Task.Delay(900);
    }
    async Task Backfill(){
        if(!Quiet())return;
        var pt=new Point(chat.Left+chat.Width/2,chat.Top+chat.Height/2);
        using(var b=bound.Paint(3)){
            CheckObserver();
            if(!Same(b)||!Hit(pt,360))return;
        }
        totals.scans++;preview="";Update("backfill","补读上屏并复核原位");
        for(int n=0;n<4;n++){
            await Task.Delay(680);
            if(!Quiet())return;
            using(var b=bound.Paint(3)){
                if(b==null)return;
                var v=await Call('B',active,0,b,n>0);
                bool confirm=n>0&&v.home==1;
                bool safe=false;
                if(v.state=="back"&&v.group==active&&Quiet()){
                    using(var other=bound.Paint(3)){
                        safe=other!=null&&Same(other,false)&&title.SequenceEqual(Pixels(b,head))&&
                            Pixels(b,chat).SequenceEqual(Pixels(other,chat));
                    }
                }
                if(confirm){
                    var r=await Call(safe?'Y':'N',0,0,null);
                    if(safe&&r.state=="restored"){
                        totals.backfill+=r.backfill;totals.returns++;
                        Lab.Log("backfill",new{at=Lab.Now,active,r.backfill,r.openGaps,v.advanced});
                    }
                    return;
                }
                if(!safe||!Quiet())return;
                CheckObserver();
                if(!Hit(pt,-360))return;
            }
        }
    }
#if LAB22
    [DllImport("user32.dll")]static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")]static extern bool IsIconic(IntPtr window);
#endif
#if LAB22 && !UNIFIED
    // Last legacy release can open only the pinned, staged desktop application.
    sealed class Upgrade29 {
        public int pid;
        public long until;
        public string phase,session,sha;
    }
    void OpenDesktop29(){
        try{
            var go=Lab.Get<Upgrade29>(Path.Combine(Lab.Control,"handoff29.json"));
            long now=(long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalSeconds;
            if(!Lab.Site||go==null||go.pid!=parent.Id||go.session!=session||go.phase!="prepare"||
                go.until<=now||go.until>now+1200||!String.Equals(parent.MainModule.FileName,
                Path.Combine(Lab.Root,"Notice22.exe"),StringComparison.OrdinalIgnoreCase))return;
            string target=Path.Combine(Path.GetDirectoryName(Lab.Root),@"Desktop\北极星.exe");
            var info=FileVersionInfo.GetVersionInfo(target);
            if(info.ProductName!="Polaris-stable"||info.ProductVersion!="0.33.0"||Lab.Digest(target)!=go.sha)return;
            Safe();
            using(var child=Lab.Launch(target,"--tray")){
                Lab.Log("recovery29",new{at=Lab.Now,action="migration-start",pid=child.Id});
            }
        }catch(Exception ex){Lab.Log("recovery29",new{at=Lab.Now,action="migration-"+ex.GetType().Name});}
    }
#endif
    async Task Run(){
        try{
#if UNIFIED
            try{DeliveryAttempt.Validate(Service28.Pending);}
            catch(Exception){Update("guarded","待核账本损坏，请人工核对","ledger_corrupt");throw new OperationCanceledException();}
#endif
            Update("ready","准备三群档案");Launch();
#if LAB22 && !UNIFIED
            OpenDesktop29();
#endif
#if UNIFIED
            long unavailable=0;
#endif
            while(true){
                bool recover=false;
                try{
                    Safe();
#if UNIFIED
                    if(!breaker.Open&&selectedTicket==null&&await Task.Run(()=>ReceptionTurn())){preview="";expected=0;Safe();}
#endif
                    if(!Front()){
#if LAB22
                        selectedTicket=null;
#endif
                        preview="";expected=0;
                        if(bound!=null)Quiet();
                        var wins=WeWindow.Unlocked()?WeWindow.All():null;
                        bound=wins!=null&&wins.Count==1&&wins[0].Dpi==96?wins[0]:null;
                        if(!Front()){
                            Quiet();
#if LAB22
#if UNIFIED
                            if(breaker.Open){
                                checkingRescue=false;
                                Update("standby","布局熔断，等待企微前台恢复","layout");
                                await Task.Delay(10000);continue;
                            }
                            if(unavailable==0)unavailable=Now;
                            if(Now-unavailable>=90000){
                                Update("recoverable","企微暂时不在前台，将退避重试","background");
                                return;
                            }
#endif
                            if(await RecoverForegroundDedicated())continue;
#else
                            Update("standby","等待企微前台和解锁");
#endif
                            await Task.Delay(1200);continue;
                        }
                    }
#if UNIFIED
                    unavailable=0;
#endif
                    CheckObserver();
                    var v=await Observe();
                    if(v==null){await Task.Delay(phase=="confirm"?350:1200);continue;}
                    retries=0;
#if LAB22
                    NoteForegroundStable();
#endif
#if LAB19
#if UNIFIED
                    if(!String.IsNullOrEmpty(v.ticket)&&Quiet()&&guard.SendIdle(Now)){
                        // Finish the current transaction, including receipt, before a normal upgrade.
                        Safe();
                        using(var layout=new System.Threading.Mutex(false,WindowGuard.LayoutMutex)){
                            try{if(!layout.WaitOne(0))continue;}
                            catch(System.Threading.AbandonedMutexException){layout.ReleaseMutex();continue;}
                            delivering=true;
                            try{if(await AutoReply(v))continue;}
                            finally{
                                layout.ReleaseMutex();
                                delivering=false;
                                selectedTicket=null;
                                bound=null;expected=active=0;
                                if(File.Exists(Service28.Pending))throw new OperationCanceledException();
                            }
                        }
                    }
#else
                    if(!String.IsNullOrEmpty(v.ticket)&&Quiet()&&guard.SendIdle(Now)&&await AutoReply(v))continue;
#endif
#endif
#if LAB22
                    if(bound!=null&&v.dest>=1&&(v.dest<=LastRoom||v.dest==250)&&v.dest!=active&&Quiet()){
                        await SearchRoom(v.dest,v.query);
                    }else if(v.sweep==1&&Quiet()){
                        await SweepSidebar();
                    }
                    await Task.Delay(1900);
#else
                    if(v.scan==1&&Quiet()){await Backfill();await Task.Delay(600);continue;}
                    // Return to an unfinished preview quickly, but never publish
                    // until the same conversation and last bubble are checked again.
                    bool stay=wait.Stay(active,v.preview,v.unread,Now);
                    await Task.Delay(stay?950:v.unread>0?400:2400);
                    if(!Quiet()||stay)continue;
                    await MoveToRoom(schedule.Next(active,v.unread,v.revisit,Now));
#endif
                }catch(OperationCanceledException){throw;}
                catch(Exception e){
#if LAB22
                    selectedTicket=null;
#endif
                    Safe();preview="";expected=0;totals.retries++;
                    string why=e is InvalidOperationException?e.Message:e.GetType().Name;
                    Update("recover","重新核对窗口和读取器",why);
                    if(++retries>3)throw;
                    recover=true;
                }
                if(recover){await Task.Delay(1800);Safe();Launch();}
            }
        }catch(OperationCanceledException){preview="";Update("drained","已暂停");}
        catch(Exception e){preview="";Update("blocked","需复核",e is InvalidOperationException?e.Message:e.GetType().Name);}
        finally{
#if UNIFIED
            Lab.Terminate(reception);
#endif
            Lab.Terminate(reader);
        }
    }
#if UNIFIED
    internal static int RunEngine(string[] args){
#else
    [STAThread]static int Main(string[] args){
#endif
        if(args.Length==1&&args[0]=="--self-test"){
#if UNIFIED
            if(!Service28.Resources(false))return 10;
#else
            if(!Valid())return 10;
#endif
#if LAB19
            if(!SendLedger.Test()||!CheckHotkeys())return 29;
#if LAB22
            if(!CheckPasteKeys()||!InputGuard.TestSyntheticInput()||!ComposerBreaker.Test()||!WindowRestorePlan.Test()||!EditorHealPolicy.Test())return 30;
#endif
#endif
            int code=InputGuard.Test();if(code==0)code=PreviewWait.Test();return code!=0?code:Schedule.Test();
        }
        if(!IsStationB()||args.Length!=3||args[0]!="integration")return 3;
        SetProcessDPIAware();
        using(var p=Process.GetProcessById(int.Parse(args[1]))){
            if(p.SessionId!=Process.GetCurrentProcess().SessionId||
#if UNIFIED
               !String.Equals(p.MainModule.FileName,Self,StringComparison.OrdinalIgnoreCase))return 4;
#else
#if LAB22
               !String.Equals(p.MainModule.FileName,Path.Combine(Lab.Root,"Notice22.exe"),StringComparison.OrdinalIgnoreCase)&&
#endif
               !String.Equals(p.MainModule.FileName,Path.Combine(Lab.Root,Manager),StringComparison.OrdinalIgnoreCase))return 4;
#endif
            bool first;
            using(var mutex=new System.Threading.Mutex(true,@"Local\Polaris-Lab16-Desktop",out first)){
                if(!first)return 5;
                Application.EnableVisualStyles();
                using(var core=new Observer(p)){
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
