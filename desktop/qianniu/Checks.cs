using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;

internal static class Checks {
    static void Require(bool ok) {
        if (!ok) throw new InvalidOperationException("check failed");
    }

    internal static int Run() {
        var a=new Probe.Rect {left=-100,top=0,right=0,bottom=100};
        var b=new Probe.Rect {left=0,top=0,right=100,bottom=100};
        var q=new List<Probe.Rect>{a};
        var w=new List<Probe.Rect>{b};
        Require(Probe.Layout(q,w)=="separate");
        b.left=-1;
        w.Add(b);
        Require(a.Overlap(b)==100 && Probe.Layout(q,w)=="overlap");
        w.Clear();
        Require(Probe.Layout(q,w)=="unknown");
        w.Add(new Probe.Rect());
        Require(Probe.Layout(q,w)=="unknown");

        string name=@"Local\PolarisTest-"+Guid.NewGuid().ToString("N");
        using (var keep=new Mutex(false,name)) {
            bool entered=false;
            Require(ForegroundInput.Run(name,100,1000,()=>{
                var t=new Thread(()=>ForegroundInput.Run(name,50,500,()=>entered=true));
                t.Start();
                t.Join();
                Require(!entered);
            }));
            try {
                ForegroundInput.Run(name,100,500,()=>{throw new FormatException();});
                return 5;
            } catch (FormatException) {}
            Require(ForegroundInput.Run(name,100,500,()=>entered=true) && entered);
            var info=new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName,
                "--test-timeout "+name) {UseShellExecute=false,CreateNoWindow=true};
            using (var child=Process.Start(info)) {
                Require(child.WaitForExit(5000) && child.ExitCode==124);
            }
            Require(!ForegroundInput.Run(name,100,500,()=>{}));
            Require(ForegroundInput.Run(name,100,500,()=>{}));
        }
        Console.WriteLine("Layout, contention, exception, watchdog, abandonment and recovery passed");
        return 0;
    }
}
