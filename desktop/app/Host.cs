using System;
using System.IO;
using System.Diagnostics;
using System.Threading;
using System.Runtime.InteropServices;
using System.Windows.Forms;

static class Host {
    [DllImport("user32.dll")]static extern bool SetProcessDPIAware();
    internal static string Name {get{return Build.Channel=="preview"?"北极星测试版":"北极星";}}
    internal static string Root {
        get{
#if QA28
            return Path.Combine(Environment.GetEnvironmentVariable("POLARIS_QA_PATH"),Build.Channel);
#else
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Polaris","desktop",Build.Channel);
#endif
        }
    }
    public static string StartPath;
    public static string Restart="";
    internal static string Suffix {get{
#if QA28
        return "qa-"+new DirectoryInfo(Path.GetDirectoryName(Root)).Name+"-"+Build.Channel;
#else
        return Build.Channel;
#endif
    }}
    internal static string Signal {get{return @"Local\PolarisOpen-"+Suffix;}}
    internal static void Ready(string run){
        new Slots(Root).Write(run+".ready",Build.Number);
    }
    internal static bool StartAndWait(string exe,string args,int limit){
        using(var p=Process.Start(new ProcessStartInfo(exe,args){UseShellExecute=false,CreateNoWindow=true})){
            if(p.WaitForExit(limit))return p.ExitCode==0;
            p.Kill();p.WaitForExit(3000);return false;
        }
    }
    static int Supervise(bool hidden,bool watch){
        var slots=new Slots(Root);
        string baseline=Application.ExecutablePath;
        int crashes=0;
        bool reverted=false;
        while(true){
            if(!watch)slots.BeforeLaunch();
            bool trial=!watch&&slots.state.trial!="";
            // An older cached slot may not understand heartbeat-only startup.
            string id=watch?Slots.Base:trial?slots.state.trial:slots.state.current;
            string run=Guid.NewGuid().ToString("N");
            string flag=slots.FileAt(run+".ready"),request=slots.FileAt(run+".next");
            int code=-1;
            bool ready=false;
            try{
                string exe=slots.PathFor(id,baseline);
                if(trial&&!StartAndWait(exe,"--self-test",30000))throw new InvalidDataException("自检未通过");
                var start=new ProcessStartInfo(exe,"--desktop "+Process.GetCurrentProcess().Id+
                    " "+run+" "+(watch?"watch":hidden?"tray":"show")){UseShellExecute=false,WorkingDirectory=Root};
                using(var p=Process.Start(start)){
                    var timer=Stopwatch.StartNew();
                    while(!p.WaitForExit(150)){
                        if(File.Exists(flag)){ready=true;break;}
                        if(timer.Elapsed.TotalSeconds>40){
                            p.Kill();p.WaitForExit();break;
                        }
                    }
                    ready=ready||File.Exists(flag);
                    if(ready&&trial){
                        try{slots.Accept();}
                        catch{p.WaitForExit();throw;}
                    }
                    p.WaitForExit();code=p.ExitCode;
                }
            }catch(Exception e){slots.Log("启动失败 "+e.GetType().Name);}
            finally{if(File.Exists(flag))File.Delete(flag);}
            if(ready&&code==0)return 0;
            if(ready&&code==42&&File.Exists(request)){
                string next=File.ReadAllText(request);File.Delete(request);
                try{slots.Begin(next,baseline);}
                catch(Exception e){slots.Log("取消更新 "+e.GetType().Name);}
                watch=false;hidden=false;crashes=0;continue;
            }
            if(watch)return 7; // Scheduler owns the retry budget. Never show a failure dialog.
            if(trial&&!ready){slots.Reject();hidden=false;continue;}
            if(code==8)return 8;
            if(++crashes<=2){
                slots.Log("进程异常，准备第 "+crashes+" 次恢复");Thread.Sleep(800*crashes);continue;
            }
            if(!reverted && slots.Fallback()){reverted=true;crashes=0;hidden=false;continue;}
            slots.Log("自动恢复次数已用完");
#if !QA28
            MessageBox.Show("多次启动失败，已停止。请检查版本与运行记录。",Name);
#endif
            return 7;
        }
    }
    static int Desktop(string[] args){
        int pid;
        Guid run;
        if(args.Length!=4||!Int32.TryParse(args[1],out pid)||!Guid.TryParseExact(args[2],"N",out run))return 3;
        using(var parent=Process.GetProcessById(pid)){
            StartPath=parent.MainModule.FileName;
            if(parent.SessionId!=Process.GetCurrentProcess().SessionId||
                FileVersionInfo.GetVersionInfo(StartPath).ProductName!="Polaris-"+Build.Channel)return 4;
            bool fresh;
            using(var lockUi=new Mutex(true,@"Local\PolarisUI28-"+Suffix,out fresh)){
                if(!fresh)return 8;
#if QA28
                return Quality.Desktop(args[2]);
#else
                using(var ui=new Console28(args[2],args[3]!="show")){
                    if(args[3]=="watch")ui.WatchStart=true;
                    Application.Run(ui);
                }
                if(Restart=="")return 0;
                new Slots(Root).Write(args[2]+".next",Restart);
                return 42;
#endif
            }
        }
    }
    [STAThread] static int Main(string[] args){
        try{
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            if(args.Length==1&&(args[0]=="--self-test"||args[0]=="--capture")){
                int desk=PurchaseDesk.Check(false);
                if(desk!=0)return desk;
                int engine=Service28.SelfTest();
                if(engine!=0)return engine;
                return Console28.Check(args[0]=="--capture");
            }
#if QA28
#if PREVIEW
            if(args.Length==1&&args[0]=="--verify")return Quality.Verify();
#else
            if(args.Length==1&&args[0]=="--service-check")return Quality.WorkerChecks();
            if(args.Length==3&&args[0]=="integration")return Quality.MockWorker();
#endif
#elif !PREVIEW
            if(args.Length==3&&args[0]=="integration")return Observer.RunEngine(args);
#endif
            if(args.Length>0&&args[0]=="--desktop")return Desktop(args);
            bool watch=args.Length==1&&args[0]=="--watchdog";
#if PREVIEW
            if(watch)return 2;
#elif !QA28
            if(watch&&(!Lab.Site||!Environment.UserInteractive||Process.GetCurrentProcess().SessionId==0))return 2;
#endif
            if(!watch&&args.Length!=0&&(args.Length!=1||args[0]!="--tray"))return 2;
            bool first;
            using(var mutex=new Mutex(true,@"Local\PolarisHost28-"+Suffix,out first))
            using(var open=new EventWaitHandle(false,EventResetMode.AutoReset,Signal)){
                if(!first){if(args.Length==0)open.Set();return 0;}
                if(!Watchdog.Allow(args.Length==0,watch,DateTime.UtcNow.Ticks/TimeSpan.TicksPerSecond))return 0;
                return Supervise(args.Length==1,watch);
            }
        }catch(Exception e){
            try{
                var cause=e.GetBaseException();
                var method=cause.TargetSite;
                var origin=method==null||method.DeclaringType==null?"":method.DeclaringType.Name+"."+method.Name;
                new Slots(Root).Log("进程退出 "+cause.GetType().Name+" "+origin);
            }catch{}
            return 9;
        }
    }
}