// Only linked by check.py into temporary builds signed with a disposable key.
#if QA28
using System;
using System.IO;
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
        if(mode=="tray"){
            using(var ui=new Console28(run,true)){
                ui.Opacity=0;ui.ShowInTaskbar=false;
                var timer=new System.Windows.Forms.Timer{Interval=1300};
                timer.Tick+=delegate{
                    timer.Stop();
                    if(!ui.Visible&&File.Exists(At(run+".ready")))File.WriteAllText(At("tray-ok"),"yes");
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
        if(mode=="crash")return 5;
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
    internal static int WorkerChecks(){
        Directory.CreateDirectory(Lab.Run);Directory.CreateDirectory(Lab.Control);
        try{
            using(var s=new Service28()){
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
                while(s.Running&&DateTime.UtcNow<deadline){System.Threading.Thread.Sleep(100);s.Pulse();}
                Assert(!s.Running&&!s.Resume);
                File.WriteAllText(At("mock"),"normal");
                s.Start(false);s.Stop(true);Assert(!s.Resume&&!s.Running);
            }
            File.WriteAllText(At("service-report"),count+" service checks passed");return 0;
        }catch(Exception e){File.WriteAllText(At("service-report"),e.ToString());return 8;}
    }
#endif
    internal static int Verify(){
        try{
            string dir=Environment.GetEnvironmentVariable("POLARIS_QA_PATH");
            string source=Path.Combine(dir,"dist","preview");
            string json=File.ReadAllText(Path.Combine(source,"latest.json"));
            var p=Package.Parse(json);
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
            Assert(!Service28.StaleRecovery(100,true,0)&&!Service28.StaleRecovery(200,false,2));
            Assert(Service28.Retry(2,false)&&!Service28.Retry(3,false)&&!Service28.Retry(1,true));
            Assert(Feed.Download(slots,null).sha==p.sha);
            Assert(Gitee.Installed&&Gitee.Download(slots).sha==p.sha);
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