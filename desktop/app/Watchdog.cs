using System;
using System.IO;
using System.Threading;

static class Watchdog {
    const string StopFile="manual-stop", History="watchdog-attempts";
    internal static bool Disabled {get{return File.Exists(Path.Combine(Host.Root,StopFile));}}
    internal static int Backoff(int failures){
        return Math.Min(60,2<<Math.Min(5,Math.Max(0,failures-1)));
    }
    internal static void Stop(){new Slots(Host.Root).Write(StopFile,"manual");}
    internal static bool Allow(bool manual,bool watch,long now){
        string marker=Path.Combine(Host.Root,StopFile);
        if(manual){
            Directory.CreateDirectory(Host.Root);
            File.Delete(marker);
            File.Delete(Path.Combine(Host.Root,History));
            return true;
        }
        if(Disabled)return false;
        if(!watch)return true;
        Mutex ui;
        if(Mutex.TryOpenExisting(@"Local\PolarisUI28-"+Host.Suffix,out ui)){
            ui.Dispose();return false;
        }
        var slots=new Slots(Host.Root);
        string path=slots.FileAt(History);
        var times=new System.Collections.Generic.List<long>();
        if(File.Exists(path)){
            foreach(string line in File.ReadAllLines(path)){
                long t=Int64.Parse(line);
                if(t>now-1800)times.Add(t);
            }
        }
        if(times.Count>=3||times.Exists(t=>t>now-50))return false;
        times.Add(now);
        slots.Write(History,String.Join("\n",times));
        slots.Log("看门狗恢复托盘 "+times.Count+"/3"+(times.Count==3?"，进入冷却，半小时内最多三次":""));
        return true;
    }
}
