#if !PREVIEW && !QA28
using System;
using System.IO;
using System.Net;
using System.Linq;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

// Lives on the employee desktop. The station service and scheduler keep their original account.
sealed partial class Console28 {
    static readonly string Base29=Path.GetDirectoryName(Lab.Root);
    static readonly string OldNotice=Path.Combine(Lab.Root,"Notice22.exe");
    static readonly string Entry29=Path.Combine(Base29,@"Desktop\北极星.exe");
    const string Legacy="PolarisPurchase22";
    sealed class Ticket {
        public int pid,worker;
        public string session,sha,phase;
        public bool armed;
        public long until;
    }
    sealed class PingClient:WebClient {
        protected override WebRequest GetWebRequest(Uri u){
            var r=(HttpWebRequest)base.GetWebRequest(u);
            r.AllowAutoRedirect=false;r.Timeout=4500;r.ReadWriteTimeout=4500;return r;
        }
    }
    DateTime pingAt,startedPing,attempt;
    bool pinging,locked29,reported,boot;
    Ticket ticket;
    static void SendPing(bool locked){
        using(var c=new PingClient()){
            string key=File.ReadAllText(Path.Combine(Base29,"desktop.key")).Trim();
            if(key.Length!=48)throw new InvalidDataException();
            c.Proxy=null;
            c.Headers["Authorization"]="Bearer "+key;
            c.Headers["X-Polaris"]="1";c.Headers["Content-Type"]="application/json";
            c.UploadString("http://127.0.0.1:8716/api/desktop","POST",Lab.Json(new{action="ping",value=locked?"locked":"online"}));
        }
    }
    async void Ping29(){
        if(pinging||DateTime.UtcNow<startedPing.AddSeconds(5))return;
        pinging=true;startedPing=DateTime.UtcNow;
        try{
            bool locked=locked29||!WeWindow.Unlocked();
            await Task.Run(()=>SendPing(locked));
            if(!locked)pingAt=DateTime.UtcNow;
        }catch(WebException ex){
            if(ex.Response!=null)ex.Response.Close();
            else if(ex.Status==WebExceptionStatus.ConnectFailure&&DateTime.UtcNow>attempt.AddMinutes(1)){
                attempt=DateTime.UtcNow;
                try{
                    dynamic scheduler=Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service"));
                    scheduler.Connect();
                    dynamic job=scheduler.GetFolder(@"\").GetTask("Polaris-Station-B");
                    if(job.State!=4)job.Run(null);
                }catch{new Slots(Host.Root).Log("本机任务未连接");}
            }
        }catch(Exception){new Slots(Host.Root).Log("本机桌面心跳未通过");}
        finally{pinging=false;}
    }
    void Session29(object sender,SessionSwitchEventArgs e){
        if(e.Reason==SessionSwitchReason.SessionLock||e.Reason==SessionSwitchReason.RemoteDisconnect)locked29=true;
        if(e.Reason==SessionSwitchReason.SessionUnlock||e.Reason==SessionSwitchReason.RemoteConnect)locked29=false;
    }
    static long Epoch(){return (long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalSeconds;}
    void StationStart(){
        SystemEvents.SessionSwitch+=Session29;
        Disposed+=delegate{SystemEvents.SessionSwitch-=Session29;};
        Ping29();
        if(service.Protected||!trayStart||!String.Equals(Entry29,Host.StartPath,StringComparison.OrdinalIgnoreCase)||service.Resume)return;
        ticket=Lab.Get<Ticket>(Path.Combine(Lab.Control,"handoff29.json"));
        if(ticket==null||ticket.until<Epoch()||ticket.until>Epoch()+1200||ticket.phase!="prepare"||
           ticket.sha!=Package.Hash(Application.ExecutablePath)||ticket.sha!=Package.Hash(Entry29))return;
        var old=Lab.Get<Ticket>(Path.Combine(Lab.Run,"health.json"));
        if(old==null||!old.armed||old.pid!=ticket.pid||old.session!=ticket.session||String.IsNullOrEmpty(ticket.session))return;
        migrating=true;
    }
    void Report29(string stage){
        Lab.Put("handoff29.json",new{at=Lab.Now,stage,pid=Lab.ProcessId,old=ticket.pid,
            ticket.sha,ticket.session,boot,online=DateTime.UtcNow<pingAt.AddSeconds(15)});
    }
    void TransferBoot(){
        using(var k=Registry.CurrentUser.CreateSubKey(RunKey)){
            string cmd="\""+Entry29+"\" --tray";
            if(boot){
                k.SetValue(StartupName,cmd);
                if(!Equals(k.GetValue(StartupName),cmd))throw new IOException();
                if(Equals(k.GetValue(Legacy),"\""+OldNotice+"\""))k.DeleteValue(Legacy,false);
                if(Equals(k.GetValue("PolarisStation"),"\""+Path.Combine(Base29,"Polaris.exe")+"\" --tray"))
                    k.DeleteValue("PolarisStation",false);
                startup.CheckedChanged-=SetBoot;startup.Checked=true;startup.CheckedChanged+=SetBoot;
            }
        }
        string path=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"北极星.lnk");
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(path);
        if(File.Exists(path)&&!String.Equals(link.TargetPath,Path.Combine(Base29,"Polaris.exe"),StringComparison.OrdinalIgnoreCase)
           &&!String.Equals(link.TargetPath,Entry29,StringComparison.OrdinalIgnoreCase))throw new IOException();
        link.TargetPath=Entry29;link.Arguments="";link.WorkingDirectory=Path.GetDirectoryName(Entry29);
        link.Description="北极星";link.Save();
    }
    sealed class IsolationAck {public bool ok;public string isolated;}
    DateTime nextProtected;
    bool reporting;
    async void ReportProtected(){
        if(reporting||DateTime.UtcNow<nextProtected)return;
        reporting=true;nextProtected=DateTime.UtcNow.AddSeconds(15);
        try{
            service.ProtectedHealth();
            string body=Service28.BlockedPoll();
            await Task.Run(()=>{
                string key=File.ReadAllText(Path.Combine(Base29,"preview.key")).Trim();
                if(!System.Text.RegularExpressions.Regex.IsMatch(key,@"^[a-zA-Z0-9_-]{48}$"))throw new InvalidDataException();
                using(var c=new PingClient()){
                    c.Proxy=null;
                    c.Headers["Authorization"]="Bearer "+key;
                    c.Headers["X-Global-Staff"]="1";
                    c.Headers["X-Polaris-Client"]=Build.Number;
                    c.Headers["Content-Type"]="application/json";
                    // Discard offers. Only replay the uncertainty report for our frozen grant.
                    const string endpoint="https://ai.513sjbz.com/api/polaris-agent/purchase";
                    c.UploadString(endpoint,"POST",body);
                    if(!File.Exists(Service28.Pending))return;
                    string marker=File.ReadAllText(Service28.Pending);
                    if(!System.Text.RegularExpressions.Regex.IsMatch(marker,@"\Ajob_id=[a-f0-9]{32}\z"))return;
                    string job=marker.Substring(7);
                    foreach(string path in Directory.EnumerateFiles(Lab.Run,"event22-"+job+"-*.json")){
                        var data=Lab.Get<System.Collections.Generic.Dictionary<string,object>>(path);
                        if(data==null||!Equals(data["op"],"uncertain")||!Equals(data["id"],job))continue;
                        data["station"]="ec2b1005";data["worker"]="0.25.1";
                        var ack=new System.Web.Script.Serialization.JavaScriptSerializer()
                            .Deserialize<IsolationAck>(c.UploadString(endpoint,"POST",Lab.Json(data)));
                        if(ack!=null&&ack.ok&&ack.isolated==job)File.Delete(path);
                        break;
                    }
                }
            });
        }catch(Exception e){new Slots(Host.Root).Log("保护心跳失败 "+e.GetType().Name);}
        finally{reporting=false;}
    }
    void StationTick(){
        Ping29();
        if(service.Protected){ReportProtected();return;}
        if(!migrating)return;
        try{
            var cmd=Lab.Get<Ticket>(Path.Combine(Lab.Control,"handoff29.json"));
            if(cmd==null||ticket.until<Epoch()||cmd.until!=ticket.until||cmd.pid!=ticket.pid||
               cmd.sha!=ticket.sha||cmd.session!=ticket.session||File.Exists(Service28.Pending)||
               File.Exists(Path.Combine(Lab.Control,"stop-notices")))throw new InvalidOperationException();
            if(locked29||!WeWindow.Unlocked()||DateTime.UtcNow>pingAt.AddSeconds(15))return;
            var h=Lab.Get<Ticket>(Path.Combine(Lab.Run,"health.json"));
            if(h==null||h.pid!=ticket.pid||!h.armed||h.session!=ticket.session)throw new InvalidOperationException();
            if(!reported){
                if(!Service28.Resources(true))throw new InvalidDataException();
                using(var k=Registry.CurrentUser.OpenSubKey(RunKey)){
                    var before=k==null?null:k.GetValue(Legacy);
                    if(before!=null&&!Equals(before,"\""+OldNotice+"\""))throw new InvalidOperationException();
                    boot=before!=null;
                }
                Report29("ready");reported=true;
            }
            if(cmd.phase!="commit")return;
            var p=Lab.Get<Progress16>(Path.Combine(Lab.Run,"progress.json"));
            if(h.phase!="blocked"||h.worker!=0||p==null||p.phase!="drained"||p.pending||
               p.pid!=cmd.worker||cmd.worker<1||Directory.GetFiles(Lab.Run,"receipt22-*").Length!=0)return;
            using(var manager=Process.GetProcessById(ticket.pid)){
                if(manager.SessionId!=Process.GetCurrentProcess().SessionId||
                    !String.Equals(manager.MainModule.FileName,OldNotice,StringComparison.OrdinalIgnoreCase)||
                    !manager.CloseMainWindow()||!manager.WaitForExit(6500))throw new InvalidOperationException();
            }
            migrating=false;
            EnsureStopKey();
            service.Start(true);
            if(!service.Running)throw new InvalidOperationException();
            try{TransferBoot();Report29("running");}
            catch(Exception ex){Report29("entry-"+ex.GetType().Name);}
        }catch(Exception e){
            migrating=false;
            Report29("blocked-"+e.GetType().Name);
        }
    }
}
#endif
