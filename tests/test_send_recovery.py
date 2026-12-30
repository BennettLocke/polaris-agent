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
    send = (source[source.index("    static bool CheckChat"):source.index("    void Press")]
            + source[source.index("    async Task WaitForIdle"):])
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
        public bool conflict;
        public bool Used(int a,string b,int c){return conflict;}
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
    string selectedTicket=new string('a',32);
    bool SelectionLive(){return Front();}
    bool ComposerFocus(IntPtr e,int field){return Front();}
    bool HotkeyHeld(){return false;}
    bool Front(){return !(scenario=="lost"&&sends>0||scenario=="predraft"&&pastes>0);}
    bool Quiet(){return guard.Sample(Lab.Tick(),cursor,false,true,Now);}
    void CheckNow(){Require(Quiet()&&Front(),"input");}
    void Require(bool ok,string error){if(!ok)throw new InvalidOperationException(error);}
    void Update(string a,string b,string c=""){}
    void CheckObserver(){}
    bool HasOpenMenu(){return false;}
    void DismissOpenMenuSafe(){}
    bool NoticeInputReady(){return scenario!="clip";}
    Task RecoverForegroundDedicated(){return Task.FromResult(true);}
    IntPtr FocusedControl(){return new IntPtr(1);}
    void EditorReady(IntPtr e){CheckNow();}
    void PauseIme(IntPtr e,ref IntPtr i){}
    IntPtr ImmGetDefaultIMEWnd(IntPtr e){return IntPtr.Zero;}
    void ImeCommand(IntPtr e,int k,int v,out IntPtr z){z=IntPtr.Zero;}
    int BoundsOf(int x){return x;}
    void Press(Point p,int e,IntPtr z){}
    bool Same(Bitmap b,bool checkChat=true){return scenario!="dirty"||sends==0;}
    bool SameEntry(byte[] a,byte[] b,int width){return a.SequenceEqual(b);}
    bool Changed(){return scenario=="chatter" || sends>0 && (scenario=="before"||scenario=="received"||(scenario=="retained"&&sends>1));}
    byte[] Pixels(Bitmap b,int field){return new[]{(byte)(field==2&&Changed()?9:field)};}
    void Audit(Frame f,string a,string cause="",bool submitted=false,bool cleared=false){
        Console.WriteLine(scenario+" "+Now+" "+a+" "+cause);
        if(a=="confirmed")confirmed++;
    }
    Task<bool> ClearOwnDraft(IntPtr e,byte[] d){return Task.FromResult(scenario=="retained");}
    int fault;
    Task ReportFault(int n){fault=n;return Task.FromResult(true);}
    Task<Frame> Inspect(Frame v,char op){return Task.FromResult(v);}
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op=='G')grants++;
        var answer=new Frame{group=active,ticket=selectedTicket};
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
            }else if(op=='V'&&scenario!="received"&&scenario!="before"&&scenario!="chatter"){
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
        ledger.conflict=mode=="once";
        bool pre=mode=="predraft"||mode=="once"||mode=="clip";
        bool stopped=false;
        try{AutoReply(new Frame{reply="abc\ndef"}).GetAwaiter().GetResult();}
        catch(OperationCanceledException){stopped=true;}
        Require(stopped==(!success&&!isolate&&!pre),"drain "+mode);
        if(pre){
            Require(sends==0&&grants==0&&fault==(mode=="once"?15:mode=="predraft"?6:5),"fault "+mode);
            Require(pastes==(mode=="predraft"?1:0),"pre-paste");
            if(mode=="predraft")Require(new DeliveryAttempt(Service28.Pending,selectedTicket).Frozen(),"freeze");
        }else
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
            scenario="before";sends=0;active=3;ledger.conflict=false;selectedTicket=new string('b',32);
            Now+=6000;Quiet();Now+=6000;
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
        foreach(string mode in new[]{"before","received","flash","chatter"})new Observer().Run(mode,true,false);
        foreach(string mode in new[]{"red","retained","timeout","late","dirty","stuck","moving","layout","lost"})new Observer().Run(mode,false,true);
        foreach(string mode in new[]{"offline","predraft","once","clip"})new Observer().Run(mode,false,false);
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


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_search_clears_and_collapses_on_every_exit(tmp_path):
    # Run the real native control checks, reset and selection handoff against
    # a fake desktop. No input APIs or actual clipboard are used.
    source = (ROOT / "desktop/lab22/NoticeSearch.cs").read_text("utf8")
    methods = source[source.index("    bool SearchFocus"):source.index("#endif")]
    driver = tmp_path / "Reset.cs"
    driver.write_text(r"""
using System;
using System.Drawing;
using System.Threading.Tasks;
class Observer {
    static class Lab {
        public static int Now;
        public static void Log(string name,object data){}
    }
    class Frame {
        public int x=134,y=38,matches=1,Dpi=96,switches,dest;
        public string state,ticket;
        public IntPtr Handle=new IntPtr(42);
        public Rectangle guard=new Rectangle(108,22,150,32);
    }
    struct Rect {public int x,y,right,bottom;}
    Frame bound=new Frame(),totals=new Frame();
    Rectangle head=new Rectangle(316,19,200,35),chat;
    int active=0,expected,clears,clicks,reports;
    const int LastRoom=204;
    IntPtr popup,selectedFocus;
    bool open=true,focused,marked;
    string field="stale-English-UV",mode,selectedTicket;
    void Require(bool ok,string error){if(!ok)throw new InvalidOperationException(error);}
    void Update(string phase,string message,string why=""){}
    void CheckObserver(){}
    void CheckNow(){}
    string GroupName(int id){return "";}
    Rectangle BoundsOf(Rectangle box){return box;}
    bool Hit(Point pt,int d){throw new Exception();}
    bool Front(){return true;}
    bool Quiet(){return true;}
    bool PhysicalInputPressed(){return false;}
    bool SelectionLive(){return selectedFocus==FocusedControl();}
    bool IsWindowVisible(IntPtr p){return open;}
    IntPtr FocusedControl(){return mode=="main"?bound.Handle:new IntPtr(focused?1:2);}
    bool NativeEdit(string name){return name=="Edit";}
    string ControlClass(IntPtr h){return mode=="unknown"?"Other":"Edit";}
    bool ClientToScreen(IntPtr h,ref Point p){return true;}
    bool GetWindowRect(IntPtr h,out Rect r){
        r=new Rect{x=105,y=mode=="chat"?400:22,right=243,bottom=54};return true;
    }
    bool ClickClientSafe(Point p){
        Require(p.X==134&&(p.Y==38||p.Y==10),"area");focused=open=p.Y==38;return true;
    }
    IntPtr SendMessageTimeout(IntPtr h,uint op,IntPtr w,IntPtr l,int flags,int ms,out IntPtr result){
        Require(focused&&h==new IntPtr(1),"wrong edit");
        result=IntPtr.Zero;
        if(op==0xB1)marked=true;
        else if(op==0x303&&marked){clears++;field="";marked=false;}
        else if(op==0x0E)result=new IntPtr(field.Length);
        else throw new Exception("unexpected message");
        return new IntPtr(1);
    }
    IntPtr ReplaceSelection(IntPtr h,uint op,IntPtr w,string text,int flags,int ms,out IntPtr result){
        Require(focused&&h==new IntPtr(1)&&field==""&&op==0xc2,"paste");
        result=IntPtr.Zero;open=true;field=text;
        return mode=="paste"?IntPtr.Zero:new IntPtr(1);
    }
    void Press(Point p,Rectangle box,IntPtr f){focused=true;}
    Task<Frame> SearchStep(int dest,char op,string state,bool boot,IntPtr focus=default(IntPtr)){
        if(op=='S'&&(field!=""||open))throw new Exception("stale");
        if(op=='Q'){
            if(field!="百鑫"||!open)throw new Exception("query");
            if(mode=="timeout")throw new InvalidOperationException("reader-timeout");
            if(mode=="cancel")throw new OperationCanceledException();
            if(mode=="exception")throw new ApplicationException();
        }
        if(mode==op.ToString())throw new InvalidOperationException(op+"-layout");
        return Task.FromResult(new Frame{state=state,ticket="job"});
    }
    void ClickResult(Frame hit){if(mode=="click")throw new InvalidOperationException("hidden");clicks++;}
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op=='J')return Task.FromResult(new Frame{state="clicked",dest=d});
        Require(op=='U',"protocol");reports++;return Task.FromResult(new Frame());
    }
    void Run(string scenario){
        mode=scenario;
        try{SearchRoom(5,"百鑫",true).GetAwaiter().GetResult();}
        catch(OperationCanceledException){if(mode!="cancel")throw;}
        catch(ApplicationException){if(mode!="exception")throw;}
        catch(InvalidOperationException e){if(mode!="timeout"||e.Message!="reader-timeout")throw;}
        if(mode=="main"||mode=="chat"||mode=="unknown"){
            Require(clears==0&&clicks==0&&reports==1&&field=="stale-English-UV","blind clear");return;
        }
        Require(clears>=2&&!open&&field=="","cleanup "+mode);
        Require(clicks==(mode=="ok"?1:0)&&expected==(mode=="ok"?5:0),"decision "+mode);
        Require((selectedTicket=="job")==(mode=="ok"),"selection");
        Require(reports==(" S F Q paste click ".Contains(" "+mode+" ")?1:0),"report "+mode);
    }
    static void Main(){
        foreach(string scenario in "ok S F Q paste timeout cancel exception click main chat unknown".Split(' '))new Observer().Run(scenario);
    }
""" + methods.replace("Task.Delay(", "Task.Delay(0*").replace("Thread.Sleep(90)", "Thread.Sleep(0)"), "utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/warn:0", "/codepage:65001", "/r:System.Drawing.dll", driver],
                   cwd=tmp_path, check=True)
    subprocess.run([tmp_path / "Reset.exe"], cwd=tmp_path, check=True, timeout=15)
