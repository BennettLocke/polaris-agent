using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Threading;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Security.Cryptography;

static class Lab {
#if LAB19
#if LAB22
    public const string Version="0.22.1";
#else
    public const string Version="0.19.0";
#endif
#if QA28
    public static readonly string Root=Path.Combine(Host.Root,"station");
#else
    public static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Polaris-B\Lab19");
#endif
#elif LAB18
    public const string Version="0.18.0";
    public static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Polaris-B\Lab18");
#elif LAB17
    public const string Version="0.17.1";
    public static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Polaris-B\Lab17");
    public static readonly string Ledger=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Polaris\send-tests\v0171");
#else
    public const string Version="0.16.1";
    public static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Polaris-B\Lab16");
    public static readonly string Ledger=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Polaris\send-tests\v0161");
#endif
    public static readonly string Run=Path.Combine(Root,"run");
    public static readonly string Control=Path.Combine(Root,"control");
    public static string Now {get{return DateTimeOffset.Now.ToString("o");}}
    public static bool Site {get{return Environment.MachineName.Equals("HVV",StringComparison.OrdinalIgnoreCase)&&Environment.UserName=="94558";}}
    public static string Json(object v){return new JavaScriptSerializer().Serialize(v);}
    public static T Get<T>(string file) where T:class{
        try{
            using(var s=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
            using(var r=new StreamReader(s,Encoding.UTF8))return new JavaScriptSerializer().Deserialize<T>(r.ReadToEnd());
        }catch{return null;}
    }
    public static void Put(string name,object v){
        string path=Path.Combine(Run,name);
        string tmp=path+"."+ProcessId+".tmp";
        File.WriteAllText(tmp,Json(v),new UTF8Encoding(false));
        for(int i=0;;i++){
            try{if(File.Exists(path))File.Replace(tmp,path,null);else File.Move(tmp,path);return;}
            catch(IOException){if(i>=5)throw;Thread.Sleep(20);}
        }
    }
#if LAB17
    public static string Seal(string text){
        if(String.IsNullOrEmpty(text))return "";
        var bytes=Encoding.UTF8.GetBytes(text);
        return Convert.ToBase64String(System.Security.Cryptography.ProtectedData.Protect(
            bytes,null,System.Security.Cryptography.DataProtectionScope.CurrentUser));
    }
    public static string View(string data){
        if(String.IsNullOrEmpty(data))return "当前群没有待展示的建议。仅作预演。";
        try{return Encoding.UTF8.GetString(System.Security.Cryptography.ProtectedData.Unprotect(
            Convert.FromBase64String(data),null,System.Security.Cryptography.DataProtectionScope.CurrentUser));}
        catch{return "预演已过期，等待重读。";}
    }
#endif
    public static readonly int ProcessId=Process.GetCurrentProcess().Id;
#if !LAB18
    public static bool LegacyDraft(BatchPlan plan){
        var old=Get<Progress16>(Path.Combine(Run,"progress.json"));
        return old!=null&&old.verified==plan.Step&&plan.Step<30&&!plan.Pending&&
           old.phase=="blocked-draft"&&old.issue=="D-draft"&&old.target==BatchPlan.Target(plan.Step)&&
           !File.Exists(Path.Combine(Ledger,"route.txt"));
    }
#endif
    public static void Log(string name,object v){
        var path=Path.Combine(Run,name+".jsonl");
        if(File.Exists(path)&&new FileInfo(path).Length>4194304){
            string previous=path+".previous";
            if(File.Exists(previous))File.Replace(path,previous,null);else File.Move(path,previous);
        }
        File.AppendAllText(path,Json(v)+"\n",new UTF8Encoding(false));
    }
    public static string Digest(string path){
        using(var h=SHA256.Create())using(var f=File.OpenRead(path))
            return BitConverter.ToString(h.ComputeHash(f)).Replace("-","").ToLowerInvariant();
    }
#if !LAB18
    public static int Dry {
        get{
            var path=Path.Combine(Ledger,"dry.txt");
            if(!File.Exists(path))return 0;
            int value=int.Parse(File.ReadAllText(path));
            if(value<0||value>100)throw new IOException();
            return value;
        }
        set{
            var path=Path.Combine(Ledger,"dry.txt");
            File.WriteAllText(path+".tmp",value.ToString());
            if(File.Exists(path))File.Replace(path+".tmp",path,null);else File.Move(path+".tmp",path);
        }
    }
#endif
    [StructLayout(LayoutKind.Sequential)]struct Last {public uint size,tick;}
    [DllImport("user32.dll")]static extern bool GetLastInputInfo(ref Last info);
    public static uint Tick(){
        var t=new Last{size=8};
        if(!GetLastInputInfo(ref t))throw new InvalidOperationException("input");
        return t.tick;
    }
    public static void Terminate(Process child){
        if(child==null)return;
        try{if(!child.HasExited){child.Kill();child.WaitForExit(2000);}}catch(InvalidOperationException){}
        child.Dispose();
    }
    public static Process Launch(string file,string args){
        return Process.Start(new ProcessStartInfo(file,args){
            WorkingDirectory=Root,CreateNoWindow=true,UseShellExecute=false,WindowStyle=ProcessWindowStyle.Hidden});
    }
}
sealed class Request {
    public string id{get;set;}
    public string op{get;set;}
    public string session{get;set;}
}
sealed class Progress16 {
#if LAB22
    public int layoutMask,composerFailures;
    public bool composerTripped;
#endif
    public int pid{get;set;}
    public int verified{get;set;}
    public int dry{get;set;}
#if LAB17
    public string hint{get;set;}
    public string preview{get;set;}
#endif
    public bool pending{get;set;}
    public string phase{get;set;}
    public string issue{get;set;}
    public string at{get;set;}
    public int target{get;set;}
    public int recoveries{get;set;}
    public string[] events{get;set;}
}
