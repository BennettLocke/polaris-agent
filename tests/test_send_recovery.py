"""Execute the production transaction with a virtual clock and no Windows input APIs."""

import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_send_recovery_transaction(tmp_path):
    source = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    delivery = source[source.index("sealed class DeliveryAttempt"):source.index("sealed partial class Observer")]
    send = source[source.index("    async Task WaitForIdle"):]
    # Replace only the clock, key timestamp and non-deterministic cursor observation.
    transaction = send.replace("Task.Delay(", "Delay(").replace(
        "Environment.TickCount", "Now"
    ).replace("Cursor.Position", "cursor")
    driver = tmp_path / "Run.cs"
    driver.write_text(r"""
using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
static class Service28 {public static string Pending="pending";}
static class Lab {
    public static int Now;
    public static uint Tick(){return (uint)Now;}
    public static void Log(string key,object data){}
}
static class PurchaseFormat {public static bool ForRoom(string s,int g){return true;}}
""" + delivery + r"""
class Observer {
    class Frame {
        public int ambiguous=0,retry=0,group=4,fresh=0,source=7,x=1,y=1;
        public string ticket=new string('a',32),reply="abc",state,vCode="",query="";
        public int title=1,entry=3,layoutMask=15;
    }
    class Ledger {
        public bool Used(int a,string b,int c){return false;}
        public bool Cooling(){return false;}
        public void Cool(){}
        public bool Take(int a,string b,int c){return true;}
        public void ReleaseUnsent(int a,string b,int c){}
    }
    struct Key {public int flags,vk;}
    struct Stroke {public Key key;}
    class Screen {public Bitmap Paint(int n){return new Bitmap(1,1);}}
    Screen bound=new Screen();
    Ledger ledger=new Ledger();
    int active=4,head=1,chat=2,entry=3;
    byte[] title={1},body={2};
    string preview,scenario;
    Point cursor=new Point(0,0);
    InputGuard guard=new InputGuard();
    long Now;
    int sends,confirmed,pastes,grants,checks;
    long firstSend;
    bool CurrentSource(Frame f){return true;}
    bool Front(){return true;}
    bool Quiet(){return guard.Sample(Lab.Tick(),cursor,false,true,Now);}
    void CheckNow(){Require(Quiet(),"input");}
    void Require(bool ok,string error){if(!ok)throw new InvalidOperationException(error);}
    void Update(string a,string b,string c=""){}
    void CheckObserver(){}
    bool HasOpenMenu(){return false;}
    void DismissOpenMenuSafe(){}
    bool NoticeInputReady(){return true;}
    Task RecoverForegroundDedicated(){return Task.FromResult(true);}
    IntPtr FocusedControl(){return new IntPtr(1);}
    void EditorReady(IntPtr e){CheckNow();}
    void PauseIme(IntPtr e,ref IntPtr i){}
    IntPtr ImmGetDefaultIMEWnd(IntPtr e){return IntPtr.Zero;}
    void ImeCommand(IntPtr e,int k,int v,out IntPtr z){z=IntPtr.Zero;}
    int BoundsOf(int x){return x;}
    void Press(Point p,int e,IntPtr z){}
    bool Same(Bitmap b,bool checkChat=true){return scenario!="dirty"||sends==0;}
    void ChatSame(Bitmap b){Require(!Changed(),"changed");}
    bool SameEntry(byte[] a,byte[] b,int width){return a.SequenceEqual(b);}
    bool Changed(){return sends>0 && (scenario=="before"||scenario=="received"||(scenario=="retained"&&sends>1));}
    byte[] Pixels(Bitmap b,int field){return new[]{(byte)(field==2&&Changed()?9:field)};}
    void Audit(Frame f,string a,string cause="",bool submitted=false,bool cleared=false){
        Console.WriteLine(scenario+" "+Now+" "+a+" "+cause);
        if(a=="confirmed")confirmed++;
    }
    Task<bool> ClearOwnDraft(IntPtr e,byte[] d){return Task.FromResult(scenario=="retained");}
    Task ReportFault(int n){throw new Exception("unexpected requeue");}
    Task<Frame> Inspect(Frame v,char op){return Task.FromResult(v);}
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op=='G')grants++;
        var answer=new Frame{group=active,ticket=new string(grants==1?'a':'b',32)};
        if(op=='G')answer.state="authorized";
        else if(op=='X')answer.state=d==8?"confirmed":scenario=="offline"?"deferred":"isolated";
        else if(op=='H'&&d==9){
            answer.state="clean";
            if(scenario=="layout")answer.layoutMask=3;
        }else{
            checks++;
            if(scenario=="timeout"&&op=='V')Now+=14000;
            answer.state=op=='H'?"clean":"received";
            if(scenario=="flash"||scenario=="late"){
                if(checks==2)answer.state="resample";
                if(checks==3&&scenario=="late"){answer.state="failed";answer.vCode="red_alert";}
            }else if(scenario=="retained"||scenario=="stuck"){
                answer.state="busy";answer.vCode="editor_not_empty";
            }else if(op=='V'&&scenario!="received"&&scenario!="before"){
                answer.state="failed";answer.vCode="red_alert";
            }
        }
        return Task.FromResult(answer);
    }
    Task PasteNotice(IntPtr e,string s,int source){pastes++;return Task.FromResult(true);}
    IntPtr SendMessageTimeout(IntPtr e,int a,IntPtr c,IntPtr l,int x,int y,out IntPtr z){
        z=IntPtr.Zero;return new IntPtr(1);
    }
    Stroke[] SendChord(string mode,uint stamp){return new Stroke[2];}
    uint SendInput(uint count,Stroke[] keys,int size){
        sends++;
        if(sends==1)firstSend=Now;
        Lab.Now=(int)Now;
        if(scenario!="before"&&sends==1)cursor.X+=10;
        return count;
    }
    Task Delay(int ms){
        Now+=ms;
        if(scenario=="before"&&ms==260)cursor.X+=10;
        if(scenario=="moving"&&sends>0)cursor.X+=10;
        return Task.FromResult(true);
    }
    void Run(string mode,bool success,bool isolate){
        Service28.Pending=mode+".pending";
        scenario=mode;Lab.Now=0;
        Require(!Quiet(),"startup");Now=2999;
        Require(!Quiet()&&!guard.SendIdle(Now),"startup too early");
        Now=3001;Require(Quiet()&&guard.SendIdle(Now),"idle");
        bool stopped=false;
        try{AutoReply(new Frame{reply="abc\ndef"}).GetAwaiter().GetResult();}
        catch(OperationCanceledException){stopped=true;}
        Require(stopped==(!success&&!isolate),"drain "+mode);
        Require(sends==1&&grants==1&&pastes==1&&confirmed==(success?1:0),mode);
        Require(File.Exists(Service28.Pending)==stopped,"marker");
        Require(Now<35000,"bounded");
        if(mode=="before")Require(firstSend>=8261,"early send");
        if(mode=="received")Require(checks==2&&Now-firstSend>=5000,"readback");
        if(mode=="late"||mode=="flash")Require(checks==3,"resample");
        if(isolate){
            DeliveryAttempt.Validate(Service28.Pending);
            Require(new DeliveryAttempt(Service28.Pending,new string('a',32)).Frozen(),"restart");
            Require(!AutoReply(new Frame{reply="abc\ndef"}).Result&&sends==1,"duplicate");
        }
        if(!stopped){
            scenario="before";sends=0;active=3;
            AutoReply(new Frame{group=3,ticket=new string('b',32),reply="abc\ndef"}).GetAwaiter().GetResult();
            Require(confirmed==(success?2:1)&&sends==1,"queue did not continue");
        }
        if(isolate){
            File.WriteAllText(Path.Combine(mode+".pending.jobs",new string('a',32)),"broken");
            try{DeliveryAttempt.Validate(Service28.Pending);throw new Exception("corruption");}
            catch(InvalidDataException){}
        }
    }
    static void Main(){try{
        foreach(string mode in new[]{"before","received","flash"})new Observer().Run(mode,true,false);
        foreach(string mode in new[]{"red","retained","timeout","late"})new Observer().Run(mode,false,true);
        foreach(string mode in new[]{"dirty","stuck","moving","layout","offline"})new Observer().Run(mode,false,false);
        }catch(Exception e){Console.WriteLine(e.Message);Environment.Exit(1);}
    }
""" + transaction.replace("entry.Width", "400"), encoding="utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "Run.exe"
    subprocess.run([str(compiler), "/nologo", "/warn:0", "/codepage:65001", "/define:LAB22;UNIFIED",
                    "/r:System.Drawing.dll", f"/out:{exe}", str(driver),
                    str(ROOT / "desktop/lab18/Guard18.cs")], check=True, cwd=tmp_path)
    subprocess.run([str(exe)], check=True, cwd=tmp_path, timeout=15)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_dropdown_stability_and_focus_loss(tmp_path):
    source = (ROOT / "desktop/lab22/NoticeSearch.cs").read_text("utf8")
    method = source[source.index("    async Task<Frame> SearchStep"):source.index("    void ClickResult")]
    driver = tmp_path / "Search.cs"
    driver.write_text(r"""
using System;
using System.Drawing;
using System.Linq;
using System.Threading.Tasks;
class Observer {
    class Frame {
        public string state;
        public int group=1,dest=2;
        public Rectangle title,entry,guard;
    }
    class Window {
        public IntPtr Handle=new IntPtr(42);
        public Bitmap Paint(int n){return new Bitmap(390,405);}
    }
    Window bound=new Window();
    int active=1, ticks, probes, decisions;
    IntPtr popup;
    Rectangle head,entry;
    string scenario;
    Task Delay(int ms){ticks++;return Task.FromResult(true);}
    bool Front(){return true;}
    IntPtr FocusedControl(){return new IntPtr(scenario=="blur"&&ticks>=2?2:1);}
    IntPtr Overlay(Bitmap b){
        // The first frame, and only the first frame, has a stale second candidate.
        if(ticks==1 || (scenario=="late"&&decisions>0))b.SetPixel(250,180,Color.Red);
        else b.SetPixel(250,180,Color.White);
        return new IntPtr(9);
    }
    bool SearchSame(Bitmap b,bool boot){return true;}
    Rectangle BoundsOf(Rectangle r){return r;}
    byte[] Pixels(Bitmap b,Rectangle r){return new[]{b.GetPixel(250,180).G};}
    bool SameEntry(byte[] a,byte[] b,int w){return true;}
    void CheckObserver(){}
    void CheckNow(){}
    void Require(bool ok,string reason){if(!ok)throw new InvalidOperationException(reason);}
    Task<Frame> Call(char op,int g,int dest,Bitmap b,bool returning,Bitmap panel){
        Require(ticks>=3,"early");
        if(op=='q'){
            probes++;
            return Task.FromResult(new Frame{state=probes==1?"no_match":"result"});
        }
        Require(op=='Q',"protocol");
        decisions++;
        return Task.FromResult(new Frame{state="result"});
    }
    void Run(string mode,string failure){
        scenario=mode;
        try{
            SearchStep(2,'Q',"result",false,new IntPtr(1)).GetAwaiter().GetResult();
            Require(failure=="","unsafe");
        }catch(InvalidOperationException e){if(e.Message!=failure)throw;}
        if(mode=="blur")Require(decisions==0&&probes==0,"focus");
        else Require(probes==2&&decisions==1,"sampling");
    }
    static void Main(){
        new Observer().Run("ok","");
        new Observer().Run("blur","query-focus");
        new Observer().Run("late","unstable");
    }
""" + method.replace("Task.Delay(", "Delay(") + "}", encoding="utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/warn:0", "/r:System.Drawing.dll", driver],
                   cwd=tmp_path, check=True)
    subprocess.run([tmp_path / "Search.exe"], cwd=tmp_path, check=True, timeout=15)
