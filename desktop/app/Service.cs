using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Reflection;

sealed class Service28 : IDisposable {
    internal string Status {get;private set;}
    internal string Detail {get;private set;}
    internal string Alarm {get;private set;}
    internal bool Running {get;private set;}
    internal static bool StaleRecovery(long stale,bool uncertain,int failures){
        return stale>=100 && Retry(failures+1,uncertain);
    }
    internal bool Stopping {get;private set;}
    internal bool Available {get{
#if QA28 && !PREVIEW
        return Directory.Exists(Lab.Run);
#elif PREVIEW
        return false;
#else
        return Lab.Site && Directory.Exists(Lab.Run) && Directory.Exists(Lab.Control) &&
            File.Exists(Path.GetFullPath(Path.Combine(Lab.Root,@"..\AutoIM\runtime\python.exe"))) &&
            File.Exists(Path.GetFullPath(Path.Combine(Lab.Root,@"..\AutoIM\Reader15\https_preview.py")));
#endif
    }}
    internal static int SelfTest(){
#if PREVIEW
        try{new PurchaseApi().Call();return 38;}catch(UnauthorizedAccessException){}
        return typeof(Host).Assembly.GetType("Observer")==null?0:39;
#else
        return Observer.RunEngine(new[]{"--self-test"});
#endif
    }
    internal Service28(){
#if PREVIEW
        Status="本机演练";Detail="使用离线样例，不连接业务网站，不接管企业微信。";
#else
        Status=Available?"等待启动":"管理模式";
        Detail=Available?"首次使用请确认原值班程序已退出。":"此电脑可管理网站业务。执行通知需要已配置的 B 工位。";
#endif
    }
    internal static bool Retry(int faults,bool uncertain){return !uncertain && faults>0;}
    internal static bool CanSwitch(bool clean,bool receiptPending){return clean&&!receiptPending;}
#if !PREVIEW
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern uint SetThreadExecutionState(uint flags);
    internal static readonly string Modules=Path.Combine(Host.Root,"reader",Package.Hash(System.Windows.Forms.Application.ExecutablePath));
    internal static bool Resources(bool install){
        if(install)Directory.CreateDirectory(Modules);
        for(int i=0;i<Bundle.Names.Length;i++){
            string name=Bundle.Names[i];
            using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            using(var h=System.Security.Cryptography.SHA256.Create()){
                if(stream==null||BitConverter.ToString(h.ComputeHash(stream)).Replace("-","").ToLowerInvariant()!=Bundle.Hashes[i])return false;
                if(install){
                    string path=Path.Combine(Modules,name);
                    if(!File.Exists(path)){
                        stream.Position=0;
                        using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))stream.CopyTo(f);
                    }
                    if(Package.Hash(path)!=Bundle.Hashes[i])return false;
                }
            }
        }
        return true;
    }
    readonly string session=Guid.NewGuid().ToString("N");
    readonly string lease=Path.Combine(Lab.Run,"armed"),drain=Path.Combine(Lab.Run,"drain");
    readonly string enabled=Path.Combine(Host.Root,"worker.enabled");
    readonly string review=Path.Combine(Host.Root,"delivery.review");
    readonly string clean=Path.Combine(Host.Root,"clean-drain");
    internal bool Protected {get;private set;}
    internal bool Resume {get{return Available&&!Protected&&!Watchdog.Disabled&&File.Exists(enabled);}}
    bool UnsafeExit(){
        if(File.Exists(Pending)||File.Exists(review))return true;
        string path=Path.Combine(Lab.Run,"progress.json");
        if(!File.Exists(path))return false;
        var p=Lab.Get<Progress16>(path);
        if(p==null||p.pending||p.phase=="guarded"||p.phase=="recovery-unconfirmed"||
            p.issue=="recovery-unconfirmed"||p.phase=="pending"||p.phase=="verifying")return true;
        // Only a completed, explicitly requested drain can resume after upgrade.
        return p.phase=="drained"&&(String.IsNullOrEmpty(p.at)||!File.Exists(clean)||
            File.ReadAllText(clean)!=p.pid+" "+p.at);
    }
    internal void CheckProtection(bool watch){
        if(Running||!UnsafeExit())return;
        Protected=true;
        Status="已保护停机";Detail="仅上报心跳和待核对事件。请先核对历史发送和回执，再手动启动。";
        new Slots(Host.Root).Write("delivery.review","drained");
        File.Delete(enabled);
        ProtectedHealth();
    }
    internal static string BlockedPoll(){
        return Lab.Json(new{op="poll",station="ec2b1005",worker="0.25.1",desk="blocked",current=0,
            cards29=true,supplier30=true,ops31=true,ops33=true,
            health33=new{v="0.35.3",age=0,drained=1,pending=File.Exists(Pending)?1:0,restarts=0,uptime=0}});
    }
    internal void ProtectedHealth(){
        if(!Protected||Running)return;
        // Never revoke a lease belonging to a live legacy manager.
        bool first;
#if QA28
        using(var gate=new Mutex(false,@"Local\PolarisQA-"+Host.Suffix,out first)){
#else
        using(var gate=new Mutex(false,@"Local\PolarisLab16",out first)){
#endif
            if(!first)return;
            File.Delete(lease);
            Lab.Put("health.json",new{v=Build.Number,at=Lab.Now,session,armed=false,phase="drained",
                pid=Lab.ProcessId,worker=0,pending=File.Exists(Pending)?1:0});
        }
    }
    Mutex owner;
    Process worker;
    int faults;
    long retryAt;
    string last="";
    readonly Stopwatch age=new Stopwatch();
    internal void Start(bool resume){
        if(!Available||Running||Stopping)return;
        if(File.Exists(Path.Combine(Lab.Control,"stop-notices")))throw new InvalidOperationException("工位已停用");
        if(resume&&(Protected||Watchdog.Disabled||UnsafeExit()))throw new InvalidOperationException("上次发送中断，须先核对回执再手动恢复");
        bool first;
        // Old and new managers both gate on creation of this named object.
        // The handle may be disposed on the continuation after draining.
#if QA28
        owner=new Mutex(false,@"Local\PolarisQA-"+Host.Suffix,out first);
#else
        owner=new Mutex(false,@"Local\PolarisLab16",out first);
#endif
        if(!first){owner.Dispose();owner=null;throw new InvalidOperationException("已有旧版值班窗口，未接管");}
        Running=true;
        try{
            if(!Resources(true))throw new InvalidDataException("读取器校验失败");
            if(!resume){
                File.Delete(Pending);File.Delete(review);Protected=false;
            }
            File.Delete(clean);
            if(File.Exists(drain))File.Delete(drain);
            File.WriteAllText(lease,session);
            File.WriteAllText(enabled,"enabled");
#if !QA28
            SetThreadExecutionState(0x80000003);
#endif
            misses=healthyReads=lastGroup=0;lastSwitch=0;faults=0;live.Restart();logged=-1;lastReading=good=0;degraded=samples=peak=0;Launch();
        }catch{Stop(true);throw;}
    }
    internal static string Pending {get{return Path.Combine(Host.Root,"delivery.pending");}}
    void Launch(){
        retryAt=0;last="";wireStale=badAt=-1;restartLink=false;symptom=Alarm="";
        Status="启动中";Detail="正在核对企微窗口，F10 可紧急停止。";
        worker=Lab.Launch(System.Windows.Forms.Application.ExecutablePath,"integration "+Lab.ProcessId+" "+Lab.Tick());
        age.Restart();
    }
    void Release(){
        if(owner==null)return;
        if(worker!=null){worker.Dispose();worker=null;}
        Running=false;
        try{Lab.Put("health.json",new{v=Build.Number,at=Lab.Now,session,armed=false,phase="stopped",pid=Lab.ProcessId,worker=0});}
        catch(IOException){}
#if !QA28
        SetThreadExecutionState(0x80000000);
#endif
        try{
            if(File.Exists(lease)&&File.ReadAllText(lease)==session)File.Delete(lease);
            if(File.Exists(drain)&&File.ReadAllText(drain)==session)File.Delete(drain);
        }finally{owner.Dispose();owner=null;}
    }
    internal void Stop(bool disable){
        Alarm="";
        if(disable&&File.Exists(enabled))File.Delete(enabled);
        if(!Running)return;
        try{
            if(File.Exists(lease))File.Delete(lease);
            if(worker!=null&&!worker.HasExited&&!worker.WaitForExit(650)){worker.Kill();worker.WaitForExit(2000);}
            Status="已停止";Detail="不会继续发信。如有未确认记录，请先核对。";
        }finally{Release();}
    }
    internal async Task<bool> Drain(bool disable){
        if(disable&&File.Exists(enabled))File.Delete(enabled);
        if(!Running)return disable||!File.Exists(Pending);
        if(Stopping)return false;
        Stopping=true;
        try{
            Status="等待空闲";Detail="等待本次操作和回读结束，期间不领取下一条。";
            File.WriteAllText(drain,session);
            var watch=Stopwatch.StartNew();
            while(Running&&!worker.HasExited&&watch.Elapsed.TotalSeconds<60)await Task.Delay(180);
            if(!Running)return false;
            if(!worker.HasExited){
                if(File.Exists(drain)&&File.ReadAllText(drain)==session)File.Delete(drain);
                Detail="未等到安全退出，取消切换。";return false;
            }
            var p=Lab.Get<Progress16>(Path.Combine(Lab.Run,"progress.json"));
            bool ok=CanSwitch(worker.ExitCode==0&&p!=null&&p.pid==worker.Id&&p.phase=="drained",File.Exists(Pending));
            if(ok&&!p.pending&&!String.IsNullOrEmpty(p.at))new Slots(Host.Root).Write("clean-drain",p.pid+" "+p.at);
            Release();Status="已停止";
            if(!ok){new Slots(Host.Root).Write("delivery.review","drain");Stop(true);CheckProtection(true);Detail="回读结果不明，未切换版本。请核对并手动恢复。";}
            else Detail="已完成本次操作。";
            return ok;
        }finally{Stopping=false;}
    }
    readonly Stopwatch live=new Stopwatch();
    long logged=-1,good=0,lastReading=0;
    int samples=0,degraded=0,peak=0,misses=0,healthyReads=0,lastGroup=0;
    string watched="";
    long lastSwitch,wireStale=-1,badAt=-1;
    string symptom="";
    bool restartLink;
    static string Symptom(string issue,string wire){
        if(wire=="stale")return "通知连接无心跳";
        if(wire=="offline")return "网站连接中断";
        switch(issue){
            case "locked":return "请解锁 B 电脑";
            case "missing":return "请确认企业微信已登录";
            case "draft":case "busy":return "请核实输入框中的草稿";
            case "window_bounds":return "企微外框偏移或尺寸异常，请一键平铺三窗";
            case "composer_not_visible":return "请切回可发言群并清除输入框遮挡";
            case "multiple":return "有多个企业微信窗口";
            case "title":case "background":case "layout":case "scale":case "restoring":case "minimized":
                return "请检查企微窗口和登录状态";
            default:return "";
        }
    }
    sealed class Link29 { public long at; public string state; }
    void Monitor(Progress16 p){
        long seconds=live.ElapsedMilliseconds/1000;
        bool fresh=p!=null&&p.pid==worker.Id;
        string phase=fresh?p.phase:"starting",issue=fresh?p.issue:"";
        var network=Lab.Get<Link29>(Path.Combine(Lab.Run,"purchase22.json"));
        long now=(long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalSeconds;
        string wire=network==null||now-network.at>18?"stale":network.state;
        int mb=(int)(worker.WorkingSet64/1048576);
        peak=Math.Max(peak,mb);
        if(fresh&&p.dry!=lastReading){
            if(p.dry<lastReading)healthyReads=0;
            else if(++healthyReads>=2)misses=0;
            lastReading=p.dry;good=seconds;
        }
        if(fresh&&p.at!=watched){
            watched=p.at;
            // A fresh sidebar-only sample is a healthy idle reader after login.
            if(phase=="navigation_idle"){good=seconds;misses=0;}
            if(p.target>0&&p.target!=250&&p.target!=lastGroup){
                lastGroup=p.target;lastSwitch=seconds;misses=0;
            }
            if(phase=="defer"&&p.target!=250&&!String.IsNullOrEmpty(issue)&&issue!="input"){
                healthyReads=0;misses++;
            }
        }
        bool slow=seconds-good>=75||age.Elapsed.TotalSeconds>40||misses>=2;
        bool fault=slow||wire=="offline"||wire=="stale"||phase=="recover";
        if(!fault)degraded=0;
        int pending=Directory.GetFiles(Lab.Run,"receipt22-*.json").Length;
        string quarantine=Path.Combine(Lab.Run,"quarantine22");
        string problem=Symptom(issue,wire);
#if LAB22
        bool tripped=fresh&&p.composerTripped;
        if(tripped)problem="输入框自愈连续失败 3 次，已熔断保号。请切回可发言群并清除遮挡";
#else
        bool tripped=false;
#endif
        bool damaged=Directory.Exists(quarantine)&&Directory.EnumerateFiles(quarantine,"*.bad").Any();
        if(problem==""&&damaged)
            problem="已隔离损坏的回执或事件，请核对本机记录";
        if(problem!=symptom){symptom=problem;badAt=seconds;Alarm="";}
        if(problem!=""&&(tripped||damaged||seconds-badAt>=90)){Alarm=problem;Status="需要检查";Detail=problem+"。恢复后将继续处理有效任务。";}
        if(wire!="stale")wireStale=-1;
        else if(wireStale<0)wireStale=seconds;
        restartLink=wireStale>=0 && StaleRecovery(seconds-wireStale,File.Exists(Pending),faults);
        if(logged<0||seconds-logged>=60){
            logged=seconds;samples++;if(fault)degraded++;
            Lab.Log("stability29",new{at=Lab.Now,session,seconds,phase,issue,wire,reads=lastReading,mb,peak,
                restarts=faults,pending,fault,samples,degraded,misses,secondsSinceSwitch=seconds-lastSwitch});
        }
        if(slow&&!tripped)Status="巡检等待中";
        Lab.Put("health.json",new{v=Build.Number,at=Lab.Now,session,armed=true,mode="integration",
            version=Path.GetFileName(Modules),phase="running",pid=Lab.ProcessId,worker=worker.Id,restarts=faults,
            uptime=seconds,age=age.ElapsedMilliseconds/1000,observed=phase,issue,wire,mem=mb,peak,reads=lastReading,
#if LAB22
            layoutMask=fresh?p.layoutMask:-1,composerFailures=fresh?p.composerFailures:0,composerTripped=tripped,
#endif
            secondsSinceRead=seconds-good,secondsSinceSwitch=seconds-lastSwitch,misses,pending,fault,samples,degraded});
    }
    internal void Pulse(){
        if(!Running||Stopping)return;
        if(File.Exists(Path.Combine(Lab.Control,"stop-notices"))){Stop(true);return;}
        var p=Lab.Get<Progress16>(Path.Combine(Lab.Run,"progress.json"));
        if(p!=null&&p.pid==worker.Id&&p.at!=last){
            last=p.at;age.Restart();
            Status=p.phase=="standby"?"等待企微":"运行中";
            Detail=p.hint;
        }
        bool stale=restartLink&&!File.Exists(Pending);
        if(retryAt!=0){
            if(!Resume||UnsafeExit()){Stop(true);CheckProtection(false);return;}
            if(live.ElapsedMilliseconds<retryAt)return;
            var previous=worker;
            try{
                new Slots(Host.Root).Log("恢复执行器 "+faults);
                Launch();
                previous.Dispose();
            }catch(Exception ex){
                worker=previous;
                retryAt=live.ElapsedMilliseconds+1000L*Watchdog.Backoff(++faults);
                Alarm="执行器启动失败，等待重试 "+ex.GetType().Name;
            }
            return;
        }
        if(worker.HasExited||age.Elapsed.TotalSeconds>55||stale){
            if(!worker.HasExited){worker.Kill();worker.WaitForExit(2500);}
            if(!worker.HasExited||!Resume||!Retry(++faults,UnsafeExit())){
                Stop(true);CheckProtection(false);Alarm=Detail="执行异常或有未确认发送，已暂停，请核对通知记录。";return;
            }
            retryAt=live.ElapsedMilliseconds+1000L*Watchdog.Backoff(faults);
            Status="等待恢复";Detail="执行器暂时不可用，正在退避重启。";
            return;
        }
        try{Monitor(p);}
        catch(IOException){}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
    }
    public void Dispose(){Stop(false);}
#else
    internal bool Resume {get{return false;}}
    internal void Start(bool resume){throw new InvalidOperationException("演练版禁止接管企微");}
    internal void Stop(bool disable){}
    internal Task<bool> Drain(bool disable){return Task.FromResult(true);}
    internal void Pulse(){}
    public void Dispose(){}
#endif
}