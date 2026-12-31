// Only linked by check.py into temporary builds signed with a disposable key.
#if QA28
using System;
using System.IO;
using System.Drawing;
using System.Collections.Generic;
static class Quality {
    static int count;
    static void Assert(bool ok){
        count++;
        if(!ok)throw new Exception("Check "+count);
    }
    static void Deny(Action action){
        try{action();}catch{Assert(true);return;}
        throw new Exception("Unexpectedly accepted at "+(count+1));
    }
    static string At(string n){return Path.Combine(Host.Root,n);}
    internal static int Desktop(string run){
        string mode=File.ReadAllText(At("scenario"));
        File.AppendAllText(At("launches"),Build.Number+"\n");
        if(mode=="hold"){
            Host.Ready(run);
            using(var open=System.Threading.EventWaitHandle.OpenExisting(Host.Signal)){
                File.WriteAllText(At("holding"),"ready");
                return open.WaitOne(15000)?0:17;
            }
        }
        if(mode=="tray"){
            using(var ui=new Console28(run,true)){
                ui.Opacity=0;ui.ShowInTaskbar=false;
                var timer=new System.Windows.Forms.Timer{Interval=1300};
                timer.Tick+=delegate{
                    timer.Stop();
                    if(!ui.Visible&&File.Exists(At(run+".ready")))
                        File.WriteAllText(At("tray-ok"),ui.RecallCheck().ToString());
                    System.Windows.Forms.Application.Exit();
                };
                timer.Start();
                System.Windows.Forms.Application.Run(ui);timer.Dispose();
            }
            return 0;
        }
        if(mode=="bad-start"&&Build.Number=="0.29.1")return 15;
        Host.Ready(run);
        if(mode=="crash"&&Build.Number=="0.29.1")return 16;
        if(mode=="manual"&&Build.Number=="0.29.1"){
            new Slots(Host.Root).Write(run+".next","base");return 42;
        }
        return 0;
    }
#if !PREVIEW
    internal static int MockWorker(){
        var deadline=DateTime.UtcNow.AddSeconds(15);
        string mode=File.ReadAllText(At("mock"));
        if(mode=="crash"){
            Lab.Put("progress.json",new Progress16{pid=Lab.ProcessId,phase="recoverable",at=Lab.Now});
            return 5;
        }
        File.WriteAllText(Service28.Pending,"fake-reservation");
        Lab.Put("progress.json",new Progress16{pid=Lab.ProcessId,phase="verifying",at=Lab.Now});
        while(!File.Exists(Path.Combine(Lab.Run,"drain"))){
            if(DateTime.UtcNow>deadline)return 6;
            System.Threading.Thread.Sleep(20);
        }
        System.Threading.Thread.Sleep(400);
        if(mode!="unknown")File.Delete(Service28.Pending);
        Lab.Put("progress.json",new Progress16{pid=Lab.ProcessId,phase="drained",at=Lab.Now});
        return 0;
    }
    sealed class HealthCheck {public bool armed;public string phase;public int worker,pending;}
    static void WatchdogChecks(){
        using(var ui=new System.Threading.Mutex(false,@"Local\PolarisUI28-"+Host.Suffix))
            Assert(!Watchdog.Allow(false,true,1000));
        Assert(!File.Exists(At("watchdog-attempts")));
        Watchdog.Stop();
        Assert(!Watchdog.Allow(false,true,1000)&&!Watchdog.Allow(false,false,1000));
        Assert(Watchdog.Allow(true,false,1000)&&!File.Exists(At("manual-stop")));
        Assert(Watchdog.Allow(false,true,1000)&&!Watchdog.Allow(false,true,1001));
        Assert(Watchdog.Allow(false,true,1060)&&Watchdog.Allow(false,true,1120));
        Assert(!Watchdog.Allow(false,true,1180)&&Watchdog.Allow(false,true,2800));
        foreach(string phase in new[]{"pending","guarded","recovery-unconfirmed","drained","verifying"}){
            File.WriteAllText(At("worker.enabled"),"enabled");
            File.WriteAllText(Path.Combine(Lab.Run,"armed"),"stale");
            Lab.Put("progress.json",new Progress16{phase=phase,at=Lab.Now});
            if(phase=="pending"||phase=="verifying")File.WriteAllText(Service28.Pending,"2311");
            using(var s=new Service28()){
                s.CheckProtection(true);
                Assert(s.Protected&&!s.Resume&&!s.Running);
                Deny(()=>s.Start(true));
                s.ProtectedHealth();
                var h=Lab.Get<HealthCheck>(Path.Combine(Lab.Run,"health.json"));
                Assert(!h.armed&&h.worker==0&&h.phase=="drained"&&!File.Exists(Path.Combine(Lab.Run,"armed")));
                string body=Service28.BlockedPoll();
                Assert(body.Contains("\"op\":\"poll\"")&&body.Contains("\"desk\":\"blocked\"")&&!body.Contains("2311"));
                if(phase=="pending")Assert(h.pending==1&&File.ReadAllText(Service28.Pending)=="2311");
            }
            File.Delete(Service28.Pending);File.Delete(At("delivery.review"));
        }
        Lab.Put("progress.json",new Progress16{phase="recoverable",at=Lab.Now});
        using(var s=new Service28()){
            s.CheckProtection(true);
            Assert(!s.Resume&&!s.Protected);
            File.WriteAllText(At("worker.enabled"),"enabled");
            s.CheckProtection(true);
            Assert(s.Resume&&!s.Protected);
            Watchdog.Stop();Assert(!s.Resume);
            File.Delete(At("manual-stop"));File.Delete(At("worker.enabled"));
        }
        File.Delete(Path.Combine(Lab.Run,"progress.json"));
    }
    internal static int WorkerChecks(){
        Directory.CreateDirectory(Lab.Run);Directory.CreateDirectory(Lab.Control);
        try{
            using(var s=new Service28()){
                WatchdogChecks();
                Assert(s.Available&&!s.Resume);
                File.WriteAllText(At("mock"),"normal");
                s.Start(false);
                Assert(s.Running&&s.Resume);
                using(var other=new Service28())Deny(()=>other.Start(false));
                Assert(System.Threading.SpinWait.SpinUntil(()=>File.Exists(Service28.Pending),7000));
                var wait=s.Drain(false);
                Assert(!wait.IsCompleted&&s.Stopping&&s.Running);
                Assert(wait.Result&&!s.Running&&s.Resume&&!File.Exists(Service28.Pending));
                File.WriteAllText(At("mock"),"unknown");
                s.Start(true);
                Assert(System.Threading.SpinWait.SpinUntil(()=>File.Exists(Service28.Pending),7000));
                Assert(!s.Drain(false).Result&&!s.Running&&!s.Resume&&File.Exists(Service28.Pending));
                Deny(()=>s.Start(true));
                Assert(!s.Running&&File.Exists(Service28.Pending));
                File.WriteAllText(At("mock"),"crash");
                s.Start(false);
                var deadline=DateTime.UtcNow.AddSeconds(12);
                while(s.Running&&s.Status!="等待恢复"&&DateTime.UtcNow<deadline){
                    System.Threading.Thread.Sleep(100);s.Pulse();
                }
                Assert(s.Running&&s.Resume&&s.Status=="等待恢复");
                Assert(Watchdog.Backoff(1)==2&&Watchdog.Backoff(2)==4&&Watchdog.Backoff(10)==60);
                File.WriteAllText(At("mock"),"normal");
                while(s.Running&&!File.Exists(Service28.Pending)&&DateTime.UtcNow<deadline){
                    System.Threading.Thread.Sleep(100);s.Pulse();
                }
                Assert(s.Running&&File.Exists(Service28.Pending));
                s.Stop(true);Assert(!s.Resume&&!s.Running);
            }
            File.WriteAllText(At("service-report"),count+" service checks passed");return 0;
        }catch(Exception e){File.WriteAllText(At("service-report"),e.ToString());return 8;}
    }
#endif
    static void DesktopRules(){
        var clock=new IdleClock();
        Assert(!clock.Due(0,false,false)&&!clock.Due(30000,false,false));
        Assert(!clock.Due(30001,true,false)&&!clock.Due(45000,true,false));
        clock.Touch(45000);
        Assert(!clock.Due(59999,true,false)&&clock.Due(60000,true,false));
        Assert(!clock.Due(80000,true,true)&&!clock.Due(100000,true,false));
        Assert(!clock.Due(130000,false,false));
        Assert(Console28.RegisterRecall("Ctrl + Alt + P",(mods,k)=>mods==0x4003&&k=='P'));
        Assert(Console28.RegisterRecall("shift+x",(mods,k)=>mods==0x4004&&k=='X'));
        Assert(!Console28.RegisterRecall("ctrl+alt+p",(mods,k)=>false));
        foreach(string bad in new[]{"F10","Ctrl+Ctrl+A","Ctrl+","Alt+11","Foo+P"})
            Assert(!Console28.RegisterRecall(bad,(mods,k)=>true));

        var guard=new WindowGuard();
        guard.Pause(0,1);
        Assert(guard.Waiting(299999,1)&&guard.Waiting(300000,2));
        Assert(guard.Waiting(599999,2)&&!guard.Waiting(600000,2));
        var screen=new System.Drawing.Rectangle(0,0,2560,1440);
        var zone=new System.Drawing.Rectangle(1325,0,1235,1400);
        var work=new WindowGuard.Window{process="AliWorkbench",cls="Qt5152QWindowIcon",title="千牛工作台",
            box=new System.Drawing.Rectangle(17,6,1319,680)};
        var chat=new WindowGuard.Window{process="AliWorkbench",cls=work.cls,title="",
            box=new System.Drawing.Rectangle(16,687,1310,677)};
        var main=new WindowGuard.Window{process="WXWork",cls="WeWorkWindow",title="企业微信",box=zone};
        var bar=new WindowGuard.Window{process="AliWorkbench",cls="Qt5152QWindowToolSaveBits",title="",
            box=new System.Drawing.Rectangle(1735,20,370,127)};
        var ime=new WindowGuard.Window{process="ctfmon",cls="CiceroUIWndFrame",title="",
            box=new System.Drawing.Rectangle(1500,30,180,36)};
        var group=new WindowGuard.Window{process="WXWork",cls="WeWorkConversationWindow",box=zone};
        var frame=new System.Collections.Generic.List<WindowGuard.Window>{work,chat,main,group,bar,ime};
        var layout=WindowGuard.Capture(frame);
        Assert(layout.Length==3&&layout[2].Bounds==zone);
        frame.Add(chat);Deny(()=>WindowGuard.Capture(frame));frame.RemoveAt(frame.Count-1);
        main.box.Offset(25,14);chat.box.Offset(-10,0);work.box.Offset(0,20);
        int moved=0;
        WindowGuard.Restore(layout,frame,b=>screen,(w,dest)=>{
            Assert(w!=group);
            if(w==ime||w==bar)Assert(!dest.IntersectsWith(zone)&&screen.Contains(dest));
            else Assert(dest==layout[w==main?2:w==chat?1:0].Bounds);
            w.box=dest;moved++;
        });
        Assert(moved==5);
        WindowGuard.Restore(layout,frame,b=>screen,(w,dest)=>Assert(false));
        bar.title="登录验证";bar.box.Offset(600,0);
        Assert(!WindowGuard.Escape(bar,zone,screen).HasValue);
        foreach(var area in new[]{new Rectangle(0,0,1920,1080),new Rectangle(0,0,1366,768),screen,
            new Rectangle(0,40,1920,1040),new Rectangle(45,0,1875,1080),new Rectangle(0,0,1920,1039),
            new Rectangle(-150,31,1365,715)}){
            var cells=WindowGuard.Cells(area);
            var a=cells[0];var b=cells[1];var right=cells[2];
            Assert(a.Location==area.Location&&a.Width==area.Width/2&&a.Height==Math.Round(area.Height*.48));
            Assert(b.Left==a.Left&&b.Width==a.Width&&b.Top==a.Bottom&&b.Bottom==area.Bottom);
            Assert(right.Left==a.Right&&right.Right==area.Right&&right.Top==area.Top&&right.Bottom==area.Bottom);
            Assert(!a.IntersectsWith(b)&&!a.IntersectsWith(right)&&!b.IntersectsWith(right));
        }
        var notes=new List<string>();
        var small=new Rectangle(0,0,1366,768);
        var own=new WindowGuard.Window{process="Polaris",cls=work.cls,title=work.title,box=zone};
        frame.Add(own);
        work.scale=chat.scale=1.5;
        var tiles=WindowGuard.Arrange(frame,small,(w,d)=>{
            Assert(w==work||w==chat||w==main);
            d.Width=Math.Max(d.Width,w==main?710:800);
            d.Height=Math.Max(d.Height,400);
            w.box=d;return d;
        },notes);
        Assert(tiles.Length==3&&notes.Count==3&&main.box.Right==small.Right);
        Assert(work.box.Right==main.box.Left&&chat.box.Right==main.box.Left&&work.box.Bottom==chat.box.Top);
        Assert(!work.box.IntersectsWith(main.box)&&!chat.box.IntersectsWith(main.box)&&!work.box.IntersectsWith(chat.box));
        frame.Remove(chat);notes.Clear();
        tiles=WindowGuard.Arrange(frame,small,(w,d)=>{w.box=d;return d;},notes);
        Assert(tiles.Length==2&&notes.Count==1&&notes[0].Contains("接待"));
        work.box.Offset(10,0);moved=0;
        WindowGuard.Restore(tiles,frame,b=>small,(w,d)=>{Assert(w==work&&d==tiles[0].Bounds);moved++;});
        Assert(moved==1);
        frame.Remove(work);frame.Remove(main);notes.Clear();
        Assert(WindowGuard.Arrange(frame,small,(w,d)=>{Assert(false);return null;},notes).Length==0&&notes.Count==3);
    }
    internal static int Verify(){
        try{
            string dir=Environment.GetEnvironmentVariable("POLARIS_QA_PATH");
            string source=Path.Combine(dir,"dist","preview");
            string json=File.ReadAllText(Path.Combine(source,"latest.json"));
            DesktopRules();
            var p=Package.Parse(json);
            var uri=Feed.Endpoint("https://example.invalid/stable/latest.json");
            Assert(new Uri(uri,p.sha+".exe").AbsolutePath=="/stable/"+p.sha+".exe");
            foreach(string bad in new[]{"http://example.invalid/latest.json","file:///latest.json",
                "https://example.invalid/file","https://user@example.invalid/latest.json","https://example.invalid/latest.json?q"})
                Deny(()=>Feed.Endpoint(bad));
            Deny(()=>Package.Parse(json.Replace("signature","missing")));
            Deny(()=>Package.Parse(json.Replace(p.commit,new string('a',40))));
            bool fallback=false;
            Deny(()=>Feed.WithFallback(()=>{throw new InvalidDataException();},()=>{fallback=true;return p;},true));
            Deny(()=>Feed.WithFallback(()=>{throw new System.Net.WebException("TLS",System.Net.WebExceptionStatus.TrustFailure);},
                ()=>{fallback=true;return p;},true));
            Assert(!fallback);
            Assert(p.version=="0.29.1");
            var slots=new Slots(At("checks"));
            var stable=new Slots(Path.Combine(dir,"stable"));
            stable.Write("untouched","yes");
            slots.Write("settings","saved");
            string baseline=System.Windows.Forms.Application.ExecutablePath;
            string exe=Path.Combine(source,p.sha+".exe");
            p.Check(exe);
            Deny(()=>Package.Parse(json.Replace("preview","stable")));
            Deny(()=>Package.Parse(json.Replace("0.29.1","0.29.2")));
            Deny(()=>Package.Parse(json.Replace(p.sha,new string('a',64))));
            Deny(()=>Package.Parse(json.Replace(p.sha,"../outside")));
            Deny(()=>Package.Parse(json.Replace(p.signature,"Zg==")));
            Deny(()=>Package.Parse(json.Replace(p.size.ToString(),"999999999")));
            Deny(()=>Package.Parse("{}"));
            Deny(()=>p.Check(baseline));
            Deny(()=>slots.PathFor("../fake",baseline));
            Assert(!new Service28().Available);
            Assert(!Service28.StaleRecovery(99,false,0)&&Service28.StaleRecovery(100,false,1));
            Assert(!Service28.StaleRecovery(100,true,0)&&Service28.StaleRecovery(200,false,2));
            Assert(Service28.Retry(2,false)&&Service28.Retry(3,false)&&!Service28.Retry(1,true));
            Assert(Feed.Download(slots,null).sha==p.sha);
            Assert(Gitee.Installed&&Gitee.Download(slots).sha==p.sha);
            Assert(Feed.WithFallback(()=>{throw new System.Net.WebException("offline",System.Net.WebExceptionStatus.Timeout);},
                ()=>Feed.Download(slots,source),true).sha==p.sha);
            Assert(Feed.Download(slots,source).sha==p.sha);
            Assert(slots.state.current=="base");
            slots.Begin(p.sha,baseline);slots.BeforeLaunch();
            var interrupted=new Slots(slots.root);
            interrupted.BeforeLaunch();
            Assert(interrupted.state.current=="base"&&interrupted.state.trial=="");
            Deny(()=>interrupted.Newer(json));
            slots.Accept();
            Assert(new Slots(slots.root).state.current==p.sha);
            Deny(()=>slots.Newer(json));
            slots.Begin("base",baseline);slots.BeforeLaunch();slots.Accept();
            Assert(slots.state.current=="base"&&slots.state.previous==p.sha);
            Deny(()=>slots.Newer(json));
            string slot=slots.PathFor(p.sha,baseline);
            byte[] bytes=File.ReadAllBytes(slot);bytes[500]^=1;File.WriteAllBytes(slot,bytes);
            Deny(()=>slots.Begin(p.sha,baseline));
            Assert(File.ReadAllText(stable.FileAt("untouched"))=="yes"&&File.ReadAllText(slots.FileAt("settings"))=="saved");
            Assert(!File.Exists(slots.FileAt("untouched")));
            Assert(!File.Exists(stable.FileAt("settings")));
            Assert(!new Slots(At("empty")).Fallback());
            File.WriteAllText(At("report"),count+" checks passed");return 0;
        }catch(Exception e){File.WriteAllText(At("report"),e.ToString());return 8;}
    }
}
#endif
