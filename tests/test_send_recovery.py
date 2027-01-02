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
    station = (ROOT / "desktop/sendtest/StationDesktop.cs").read_text("utf8")
    compare = station[station.index("    protected static bool SameEntry"):station.index("    protected void CheckObserver")]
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
    public static int traces;
    public static void Log(string key,object data){
        if(key!="editor-check")return;
        string json=new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(data);
        string[] fields={"at","g","round","retry","branch","before","draft","observed","mask","changed","diff","latest","latestMask"};
        if(data.GetType().GetProperties().Any(p=>!fields.Contains(p.Name)||
            !(p.PropertyType==typeof(int)||p.PropertyType==typeof(int?)||p.PropertyType==typeof(int[])||p.Name=="branch"))||
            json.Contains("abc")||json.Contains("def")||json.Contains("aaaa")||json.Length>512)
            throw new Exception("sensitive diagnostic");
        Console.WriteLine(json);traces++;
    }
}
static class PurchaseFormat {public static bool ForRoom(string s,int g){return true;}}
""" + delivery + r"""
class Observer {
    class Frame {
        public int ambiguous=0,retry=0,group=4,fresh=0,source=7,x=1,y=1;
        public string ticket=new string('a',32),reply="abc",state,vCode="",query="";
        public int title=1,layoutMask=15;public int? entry=3;
        public bool retryClear=true;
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
    byte[] title={1},body={2},blank=new byte[320];
    string preview,scenario;
    Point cursor=new Point(0,0);
    InputGuard guard=new InputGuard();
    long Now;
    int sends,confirmed,pastes,grants,checks;
    long firstSend,grantAt;
    bool CurrentSource(Frame f){return true;}
    string selectedTicket=new string('a',32);
    bool SelectionLive(){return Front();}
    bool ComposerFocus(IntPtr e,int field){return Front();}
    bool HotkeyHeld(){return false;}
    int blips;
    bool roundTwo;
    bool Flash(string kind){return scenario==kind&&roundTwo&&checks==1&&blips++<2;}
    bool Front(){return !Flash("foreground")&&!(scenario=="lost"&&sends>0||scenario=="predraft"&&pastes>0);}
    bool Quiet(){return guard.Sample(Lab.Tick(),cursor,false,true,Now);}
    void CheckNow(){Require(Quiet()&&Front(),"input");}
    void Require(bool ok,string error){if(!ok)throw new InvalidOperationException(error);}
    void Update(string a,string b,string c=""){}
    void CheckObserver(){if(sends>0&&scenario=="observer")throw new IOException("private");}
    bool HasOpenMenu(){return false;}
    void DismissOpenMenuSafe(){}
    bool NoticeInputReady(){return scenario!="clip";}
    Task RecoverForegroundDedicated(){return Task.FromResult(true);}
    IntPtr FocusedControl(){return new IntPtr(1);}
    void EditorReady(IntPtr e){
        CheckNow();
        if(checks==1&&retryWait&&scenario=="interrupted")throw new InvalidOperationException("input");
        if(sends>0&&(scenario=="menu_open"||scenario=="ime_composing"||scenario=="editor_focus_lost"))
            throw new InvalidOperationException(scenario);
        if(Flash("focus"))throw new InvalidOperationException("editor_focus_lost");
    }
    void RestoreIme(IntPtr e,IntPtr i){}
    void PauseIme(IntPtr e,ref IntPtr i){}
    IntPtr ImmGetDefaultIMEWnd(IntPtr e){return IntPtr.Zero;}
    void ImeCommand(IntPtr e,int k,int v,out IntPtr z){z=IntPtr.Zero;}
    int BoundsOf(int? x){return x.Value;}
    void Press(Point p,int e,IntPtr z){}
    bool Same(Bitmap b,bool checkChat=true){return scenario!="dirty"||sends==0;}
    static int[] Edges(int x){return new[]{x,0,x+4,20};}
""" + compare + r"""
    bool Changed(){return scenario=="chatter" || sends>0 && (scenario=="before"||scenario=="received"||(scenario=="retained"&&sends>1));}
    byte[] Pixels(Bitmap b,int field){
        if(field==3){
            byte[] pixels=new byte[320];
            if(sends>0&&(scenario=="dirty"||scenario=="pixel"&&checks==1))
                pixels[0]=pixels[12]=1;
            return pixels;
        }
        bool wrong=field==1&&(Flash("title")||scenario=="wrong"&&roundTwo&&checks==1);
        return new[]{(byte)(wrong||field==2&&Changed()?9:field)};
    }
    void Audit(Frame f,string a,string cause="",bool submitted=false,bool cleared=false){
        Console.WriteLine(scenario+" "+Now+" "+a+" "+cause);
        if(a=="confirmed")confirmed++;
    }
    Task<bool> ClearOwnDraft(IntPtr e,byte[] d){return Task.FromResult(scenario=="retained");}
    int fault, isolationCode;
    Task ReportFault(int n){fault=n;return Task.FromResult(true);}
    Task<Frame> Inspect(Frame v,char op){return Task.FromResult(v);}
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op=='X'&&d!=8)isolationCode=d;
        if(op=='G'){grants++;grantAt=Now;}
        var answer=new Frame{group=active,ticket=selectedTicket};
        if(op=='G')answer.state="authorized";
        else if(op=='X')answer.state=d==8?"confirmed":scenario=="offline"?"deferred":"isolated";
        else if(op=='H'&&d==13){answer.state="geometry";}
        else if(op=='H'&&d==9){
            answer.state="clean";
            if(scenario=="layout")answer.layoutMask=3;
        }else{
            checks++;
            if(scenario=="timeout"&&op=='V')Now+=14000;
            answer.state=op=='H'?"clean":"received";
            if(" rect pixel offset interrupted risk busyRetry deadline vOffset badMask rectTwice ".Contains(" "+scenario+" ")){
                if(scenario=="deadline"&&checks==2)Now+=7000;
                if(scenario=="risk")answer.retryClear=false;
                if(scenario=="badMask")answer.layoutMask=7;
                if(scenario=="rectTwice"&&checks==2)answer.entry++;
                if(scenario=="offset"||scenario=="vOffset"&&op=='V'||
                   checks==1&&scenario!="pixel"&&scenario!="vOffset")answer.entry++;
                if(scenario=="busyRetry"&&checks==2)answer.state="busy";
            }else if(" title foreground focus wrong ".Contains(" "+scenario+" ")){
                blips=0;
            }else if(scenario=="transient"){
                if(checks==1)answer.state="busy";
            }else if(scenario=="flash"||scenario=="late"){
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
    bool retryWait;
    Task Delay(int ms){
        if(ms==160)retryWait=true;
        Now+=ms;
        if(ms==900&&sends>0)roundTwo=true;
        if(scenario=="before"&&ms==260)cursor.X+=10;
        if(scenario=="moving"&&sends>0)cursor.X+=10;
        return Task.FromResult(true);
    }
    void Run(string mode,bool success,bool isolate){
        Service28.Pending=mode+".pending";
        scenario=mode;Lab.Now=0;Lab.traces=0;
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
        if(!pre)Require(firstSend==grantAt,"delay after grant");
        if(" title foreground focus ".Contains(" "+mode+" "))Require(checks==2,"duplicate OCR");
        if(mode=="wrong")Require(checks==1&&isolationCode==18,"wrong title");
        if(mode=="observer")Require(isolationCode==22,"observer");
        if(mode=="editor_focus_lost")Require(isolationCode==17,"focus");
        if(mode=="menu_open")Require(isolationCode==20,"menu");
        if(mode=="ime_composing")Require(isolationCode==21,"ime");
        if(mode=="dirty"||mode=="offset")Require(isolationCode==27&&checks==3&&Lab.traces==3,"editor");
        if(mode=="rect"||mode=="pixel")Require(checks==3&&Lab.traces==2&&retryWait,"retry");
        if(mode=="rectTwice")Require(checks==4&&Lab.traces==3,"second retry");
        if(mode=="badMask")Require(checks==1&&isolationCode==27,"mask");
        if(mode=="risk")Require(checks==1&&isolationCode==27,"first icon");
        if(mode=="vOffset")Require(checks==2&&isolationCode==27,"V replay");
        if(mode=="interrupted")Require(isolationCode==26,"input");
        if(mode=="busyRetry"||mode=="stuck")Require(isolationCode==12,"residue");
        if(mode=="red")Require(isolationCode==11,"red");
        if(mode=="timeout"||mode=="deadline")Require(isolationCode==14,"timeout");
        Console.WriteLine("RESULT "+mode+" code="+isolationCode+" sends="+sends+" confirmed="+confirmed);
        if(mode=="lost")Require(isolationCode==13,"window");
        if(mode=="received")Require(checks==2&&Now-firstSend>=5000,"readback");
        if(mode=="late"||mode=="flash"||mode=="transient")Require(checks==3,"resample");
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
        var a=new byte[4*4*74];var b=new byte[a.Length];
        for(int n=0;n<72;n++)b[n*16]=1;
        if(!SameEntry(a,b,4))throw new Exception("72 rejected");
        b[72*16]=1;
        if(SameEntry(a,b,4))throw new Exception("73 accepted");
        foreach(string mode in new[]{"rect","pixel","rectTwice","before","received","flash","chatter","transient","title","foreground","focus"})new Observer().Run(mode,true,false);
        foreach(string mode in new[]{"offset","badMask","interrupted","risk","busyRetry","deadline","vOffset","observer","editor_focus_lost","menu_open","ime_composing","wrong","red","retained","timeout","late","dirty","stuck","moving","layout","lost"})new Observer().Run(mode,false,true);
        foreach(string mode in new[]{"offline","predraft","once","clip"})new Observer().Run(mode,false,false);
        }catch(Exception e){Console.WriteLine(e.Message);Environment.Exit(1);}
    }
""" + transaction.replace("entry.Width", "4"), encoding="utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "Run.exe"
    subprocess.run([str(compiler), "/nologo", "/warn:0", "/codepage:65001", "/define:LAB22;UNIFIED",
                    "/r:System.Drawing.dll", "/r:System.Web.Extensions.dll", f"/out:{exe}", str(driver),
                    str(ROOT / "desktop/lab18/Guard18.cs")], check=True, cwd=tmp_path)
    subprocess.run([str(exe)], check=True, cwd=tmp_path, timeout=15)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_dropdown_stability_and_focus_loss(tmp_path):
    source = (ROOT / "desktop/lab22/NoticeSearch.cs").read_text("utf8")
    method = source[source.index("    async Task<Frame> SearchStep"):source.index("    bool SearchBandActive")]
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
    Task Delay(int ms){Require(ms==(ticks==0?800:500),"render delay");ticks++;return Task.FromResult(true);}
    bool Front(){return true;}
    IntPtr FocusedControl(){return new IntPtr(scenario=="blur"&&ticks>=2?2:1);}
    IntPtr Overlay(Bitmap b){
        // Change the selected row after the decision.
        if(scenario=="late"&&decisions>0)b.SetPixel(250,180,Color.Red);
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
        Require(ticks>=1&&ticks<=2,"render budget");
        if(op=='q'){
            probes++;
            return Task.FromResult(new Frame{state=scenario=="fast"?"result":"no_match"});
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
        if(mode=="blur")Require(decisions==0&&probes==1,"focus");
        else Require(probes==1&&decisions==(mode=="fast"?0:1)&&ticks==(mode=="fast"?1:2),"sampling");
    }
    static void Main(){
        new Observer().Run("fast","");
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
    # Run the real Qt and native checks, reset and selection handoff against
    # a fake desktop. No input APIs or actual clipboard are used.
    source = (ROOT / "desktop/lab22/NoticeSearch.cs").read_text("utf8")
    editor = (ROOT / "desktop/lab22/EditorGuard.cs").read_text("utf8")
    station = (ROOT / "desktop/sendtest/StationDesktop.cs").read_text("utf8")
    methods = (editor[editor.index("    static Stroke[] ClearAttemptKeys"):editor.index("    static bool PhysicalInputPressed")]
               + editor[editor.index("    bool ClickClientSafe"):editor.index("    void RescueComposer")]
               + station[station.index("    protected bool MainCaretIn"):station.index("    protected static Process LaunchModule")]
               + source[source.index("    bool SearchBandActive"):source.index("    void ClickResult")]
               + source[source.index("    bool SearchFocus"):source.index("#endif")])
    driver = tmp_path / "Reset.cs"
    driver.write_text(r"""
using System;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
class Observer {
    static class Cursor {public static Point Position=new Point(180,61);}
    struct Stroke {
        public int vk; public uint stamp;
        public Stroke(int v,bool up,uint t){vk=up?-v:v;stamp=t;}
    }
    int Now,searchClicks,collapses,chars,acks;
    InputGuard guard=new InputGuard();
    static class Lab {
        public static uint tick;
        public static uint Tick(){return tick;}
        public static int Now;
        public static void Log(string name,object data){}
    }
    class Frame {
        public Bitmap Paint(int n){return new Bitmap(800,600);}
        public int x=134,y=38,rows=3,candidate=1,Dpi=96,switches,dest;
        public string state,ticket;
        public int Pid=7388;
        public IntPtr Handle=new IntPtr(590694);
        public Rectangle guard=new Rectangle(108,22,150,32);
    }
    struct Rect {public int x,y,right,bottom;}
    Frame bound=new Frame(),totals=new Frame();
    Rectangle head=new Rectangle(316,19,200,35),chat;
    int active=0,expected,clears,clicks,reports;
    const int LastRoom=204;
    IntPtr popup,selectedFocus;
    bool open=true,focused,marked,qt;
    IntPtr Overlay(Bitmap panel){return bound.Handle;}
    byte[] Pixels(Bitmap b,Rectangle r){
        if(r.Top==26){
            Require(r==Rectangle.FromLTRB(82,26,246,49),"B search band");
            int white=mode=="unfocused"?0:3420;
            return Enumerable.Repeat((byte)255,4*white).Concat(Enumerable.Repeat((byte)157,4*(3772-white))).ToArray();
        }
        return new[]{(byte)(open?1:0)};
    }
    bool paused;
    void PauseIme(IntPtr e,ref IntPtr i){paused=true;i=e;}
    void RestoreIme(IntPtr e,IntPtr i){Require(e==i,"IME owner");paused=false;}
    string field="stale-English-UV",mode,selectedTicket;
    void Require(bool ok,string error){if(!ok)throw new InvalidOperationException(error);}
    void Update(string phase,string message,string why=""){}
    void CheckObserver(){}
    void CheckNow(){Require(Quiet()&&Front(),"input");}
    string GroupName(int id){return "";}
    Rectangle BoundsOf(Rectangle box){return box;}
    bool Hit(Point pt,int d){throw new Exception();}
    bool Front(){return true;}
    bool Quiet(){return guard.Sample(Lab.Tick(),Cursor.Position,false,Front(),Now);}
    bool PhysicalInputPressed(){return false;}
    bool SelectionLive(){return selectedFocus==FocusedControl();}
    bool IsWindowVisible(IntPtr p){return open;}
    struct Gui {public int size,flags; public IntPtr active,focus,capture,caret; public Rectangle rect;}
    IntPtr titleBar=new IntPtr(525168);
    bool GetGUIThreadInfo(uint tid,ref Gui gui){
        gui.flags=1;gui.active=bound.Handle;
        gui.focus=qt||mode=="main"?bound.Handle:new IntPtr(focused?1:2);
        gui.caret=gui.focus;
        gui.rect=new Rectangle(chars==2&&field!=""&&open&&popup!=IntPtr.Zero&&mode=="ok"?290:112,mode=="badcaret"?500:28,113,48);
        return tid==2244;
    }
    uint GetWindowThreadProcessId(IntPtr h,out uint pid){pid=h==new IntPtr(47)?99u:7388u;return 2244;}
    IntPtr GetAncestor(IntPtr h,int flag){return h==titleBar?h:bound.Handle;}
    IntPtr WindowFromPoint(Point p){
        if(p==new Point(1414,10))return titleBar; // Same PID, independent GA_ROOT.
        if(p==new Point(1350,38))return mode=="overlay"?titleBar:bound.Handle;
        Require(p==new Point(1414,38),"unexpected point");
        return mode=="covered"?new IntPtr(47):FocusedControl();
    }
    bool NativeEdit(string name){return name=="Edit";}
    string ControlClass(IntPtr h){return h==titleBar?"TitleBarWindow":mode=="unknown"||mode=="main"?"Other":h==bound.Handle?"WeWorkWindow":"Edit";}
    bool ClientToScreen(IntPtr h,ref Point p){p.X+=1280;return true;}
    bool ScreenToClient(IntPtr h,ref Point p){p.X-=1280;return true;}
    bool GetWindowRect(IntPtr h,out Rect r){
        r=new Rect{x=1385,y=mode=="chat"?400:22,right=1523,bottom=54};return true;
    }
    IntPtr SendMessageTimeout(IntPtr h,uint op,IntPtr w,IntPtr l,int flags,int ms,out IntPtr result){
        if(op==0x201||op==0x202){
            if(h==titleBar||h==new IntPtr(47))throw new Exception("unsafe click");
            if(op==0x202){
                focused=open=(l.ToInt32()&65535)==134;
                if(focused)searchClicks++;else collapses++;
                if(mode=="input")Lab.tick++;
            }
            result=IntPtr.Zero;return new IntPtr(1);
        }
        if(qt){
            if(!focused||h!=bound.Handle)throw new Exception("unexpected Qt input");
            if(op==0x100||op==0x101){
                Require(w.ToInt32()==35||w.ToInt32()==8,"unsafe key");
                if(op==0x100&&w.ToInt32()==35)clears++;
                if(op==0x100&&w.ToInt32()==8&&field.Length>0)field=field.Substring(0,field.Length-1);
                result=IntPtr.Zero;return new IntPtr(1);
            }
            Require(op==0x102&&paused,"unexpected text");
            result=IntPtr.Zero;field+=(char)w.ToInt32();chars++;open=true;return new IntPtr(1);
        }
        Require(focused&&h==new IntPtr(1),"wrong edit");
        result=IntPtr.Zero;
        if(op==0xB1)marked=true;
        else if(op==0x303&&marked){clears++;field="";marked=false;}
        else if(op==0x0E)result=new IntPtr(field.Length);
        else throw new Exception("unexpected message");
        return new IntPtr(1);
    }
    IntPtr ReplaceSelection(IntPtr h,uint op,IntPtr w,string text,int flags,int ms,out IntPtr result){
        Require(paused&&focused&&h==new IntPtr(1)&&field==""&&op==0xc2,"paste");
        result=IntPtr.Zero;open=true;field=text;
        return mode=="paste"?IntPtr.Zero:new IntPtr(1);
    }
    void Press(Point p,Rectangle box,IntPtr f){
        Require(p==new Point(134,38),"press");focused=true;searchClicks++;
    }
    Task<Frame> SearchStep(int dest,char op,string state,bool boot,IntPtr focus=default(IntPtr)){
        if(op=='S'&&(field!=""||open))throw new Exception("stale");
        if(op=='F'&&(!focused||field!=""))throw new Exception("uncleared");
        if(op=='Q'){
            popup=mode.StartsWith("inline")?bound.Handle:new IntPtr(77);
            if(field!="百鑫"||!open)throw new Exception("query");
            if(mode=="timeout")throw new InvalidOperationException("reader-timeout");
            if(mode=="cancel")throw new OperationCanceledException();
            if(mode=="exception")throw new ApplicationException();
        }
        if(mode==op.ToString())throw new InvalidOperationException(op+"-layout");
        return Task.FromResult(new Frame{state=state,ticket="job"});
    }
    void ClickResult(Frame hit){
        if(mode=="click")throw new InvalidOperationException("hidden");
        clicks++;
        if(popup==bound.Handle)inlineSection=new byte[]{1};
        if(!mode.EndsWith("residual")){open=focused=false;field="";}
    }
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op=='J'){acks++;Require(!open,"popup");return Task.FromResult(new Frame{state="clicked",dest=d});}
        Require(op=='U',"protocol");reports++;return Task.FromResult(new Frame());
    }
    void Run(string scenario,bool custom){
        Lab.tick=unchecked((uint)Environment.TickCount-5000);
        qt=custom;
        mode=scenario;
        Quiet();Now=3210;
        try{SearchRoom(5,"百鑫",true).GetAwaiter().GetResult();}
        catch(OperationCanceledException){if(mode!="cancel")throw;}
        catch(ApplicationException){if(mode!="exception")throw;}
        catch(InvalidOperationException e){if(mode!="timeout"||e.Message!="reader-timeout")throw;}
        Require(!paused,"IME restored");
        if(mode=="overlay"){Require(clicks==0&&reports==1&&collapses==0,"blocked margin");return;}
        if(" main chat unknown covered unfocused badcaret input ".Contains(" "+mode+" ")){
            Require(clears==0&&clicks==0&&reports==1&&field=="stale-English-UV","blind clear");return;
        }
        bool success=mode=="ok"||mode=="residual"||mode.StartsWith("inline");
        bool reset=!success||mode.EndsWith("residual");
        int expectedClicks=(mode=="S"?1:2)+(reset?1:0);
        Require(clears==expectedClicks&&searchClicks==expectedClicks&&collapses==(reset?2:1),"reopened "+mode);
        Require(!open&&field=="","cleanup "+mode);
        Require(clicks==(success?1:0)&&expected==(success?5:0)&&acks==clicks,"decision "+mode);
        Require((selectedTicket=="job")==success,"selection");
        if(success)Require(chars==(qt?2:0),"WM_CHAR");
        Require(reports==(" S F Q paste click ".Contains(" "+mode+" ")?1:0),"report "+mode);
    }
    static void Main(){
        var test=new Observer{qt=true,focused=true,mode="ok"};
        test.Quiet();test.Now=4000;
        for(int i=0;i<100;i++){
            test.field="abc";
            if(!test.ClearSearch(test.bound.Handle)||test.field!=""||!test.Quiet())
                throw new Exception("repeated clear");
        }
        Lab.tick++;
        if(test.Quiet()||test.guard.reason!="input-tick")throw new Exception("human input");
        foreach(bool qt in new[]{true,false}){
            foreach(string scenario in "ok residual inline inline-residual S F Q timeout cancel exception click covered".Split(' '))
                new Observer().Run(scenario,qt);
        }
        foreach(string scenario in "paste main chat unknown".Split(' '))new Observer().Run(scenario,false);
        foreach(string scenario in "unfocused badcaret overlay input".Split(' '))new Observer().Run(scenario,true);
    }
""" + methods.replace("Task.Delay(", "Task.Delay(0*").replace("Thread.Sleep(", "Thread.Sleep(0*"), "utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/warn:0", "/codepage:65001", "/r:System.Drawing.dll", driver,
                    ROOT / "desktop/lab18/Guard18.cs"],
                   cwd=tmp_path, check=True)
    subprocess.run([tmp_path / "Reset.exe"], cwd=tmp_path, check=True, timeout=15)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_qt_composer_without_win32_caret_requires_post_click_proof(tmp_path):
    station = (ROOT / "desktop/sendtest/StationDesktop.cs").read_text("utf8")
    editor = (ROOT / "desktop/lab22/EditorGuard.cs").read_text("utf8")
    methods = (station[station.index("    protected bool MainCaretIn"):station.index("    protected IntPtr FocusedControl")]
               + editor[editor.index("    bool ComposerFocus"):editor.index("    async Task<bool> CheckComposerRestored")])
    driver = tmp_path / "Composer.cs"
    driver.write_text(r"""
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
class Observer {
    class Frame {
        public string state="editor";
        public int group=4,Pid=7;
        public IntPtr Handle=new IntPtr(10);
        public Rectangle entry=new Rectangle(360,500,500,130);
        public Bitmap Paint(int n){return new Bitmap(1,1);}
    }
    struct Gui {
        public int size,flags;
        public IntPtr active,focus,capture,caret;
        public Rectangle rect;
    }
    Frame bound=new Frame();
    int probes,clicks,sends;
    string mode;
    bool Front(){return mode!="background"||probes<2;}
    bool EditorIdle(){return mode!="human"||probes<2;}
    bool ClientToScreen(IntPtr h,ref Point point){return true;}
    IntPtr FocusedControl(){
        if(mode=="blur"&&probes>=2)return IntPtr.Zero;
        return mode=="native"?new IntPtr(11):bound.Handle;
    }
    IntPtr WindowFromPoint(Point p){return mode=="covered"?new IntPtr(77):FocusedControl();}
    string ControlClass(IntPtr h){return mode=="unknown"?"Other":mode=="native"?"Edit":"WeWorkWindow";}
    bool NativeEdit(string name){return name=="Edit";}
    uint GetWindowThreadProcessId(IntPtr h,out uint pid){pid=mode=="foreign"?8u:7u;return 11;}
    bool GetGUIThreadInfo(uint tid,ref Gui gui){
        gui.active=gui.focus=bound.Handle;
        if(mode=="foreign-focus")gui.focus=new IntPtr(77);
        if(mode=="caret"||mode=="outside"||mode=="foreign-caret"){
            gui.caret=mode=="foreign-caret"?new IntPtr(77):bound.Handle;
            gui.rect=mode=="outside"?Rectangle.Empty:bound.entry;
        }
        return mode!="no-info";
    }
    Rectangle BoundsOf(Rectangle r){return r;}
    bool ClickClientSafe(Point point){
        if(probes!=1||!bound.entry.Contains(point))throw new Exception("wrong field");
        clicks++;return true;
    }
    Task<Frame> Call(char op,int g,int d,Bitmap b){
        if(op!='H'||g!=4||d!=0||probes!=clicks)throw new Exception("proof sequence");
        var proof=new Frame();
        if(++probes==2){
            if(mode=="wrong-room")proof.group++;
            if(mode=="moved")proof.entry=Rectangle.Empty;
        }
        return Task.FromResult(proof);
    }
    int[] ClearAttemptKeys(uint t,bool delete){return new int[0];}
    Task<bool> SendSyntheticChordAsync(Func<uint,int[]> keys,string kind,bool hold){
        if(probes!=2||clicks!=1)throw new Exception("missing post-click proof");
        sends++;return Task.FromResult(true);
    }
    void Run(string scenario,bool allowed){
        mode=scenario;
        var ok=FocusAndClearComposer(bound,false).GetAwaiter().GetResult();
        if(ok!=allowed||sends!=(allowed?1:0))throw new Exception(mode);
    }
    static void Main(){
        foreach(var mode in "no-caret caret native".Split(' '))new Observer().Run(mode,true);
        foreach(var mode in ("foreign foreign-focus foreign-caret unknown covered blur background "+
                             "outside no-info human moved wrong-room").Split(' '))new Observer().Run(mode,false);
    }
""" + methods.replace("Task.Delay(", "Task.Delay(0*") + "}", "utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/warn:0", "/r:System.Drawing.dll", driver],
                   cwd=tmp_path, check=True)
    subprocess.run([tmp_path / "Composer.exe"], cwd=tmp_path, check=True, timeout=15)


def test_direct_send_after_grant():
    source = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    path = source.split('"grant-revoked");', 1)[1].split("if(!delivery.Submitted)", 1)[0]
    assert path.count("SendInput(") == path.count("SendChord(") == 1
    assert all(token not in path for token in ("while(", "WaitForIdle", "ChatSame", "SameEntry", "await "))
    assert 'guard.RecordSyntheticInput(before,when,Lab.Tick(),pos,Cursor.Position,Now,"send")' in source

def test_probe_health_and_render_budget():
    service = (ROOT/"desktop/app/Service.cs").read_text()
    search = (ROOT/"desktop/lab22/NoticeSearch.cs").read_text()
    assert 'Task.Delay(sample==0?800:500)' in search and "sample<2" in search
    assert 'if(dest==250)return;' in search and 'Require(dest!=250,"probe-only")' in search
    assert 'phase=="defer"&&p.target!=250' in service
    assert '++healthyReads>=2' in service and 'healthyReads=0' in service
    assert 'if(!fault)degraded=0;' in service


def test_failure_codes_survive_isolation_protocol():
    import ast
    import re
    worker=(ROOT/"desktop/lab19/AutoReply.cs").read_text()
    reader=(ROOT/"desktop/lab18/flow18.py").read_text()
    server=ast.parse((ROOT/"website/purchase.py").read_text())
    allowed=next(ast.literal_eval(n.value) for n in server.body if isinstance(n,ast.Assign)
                 and getattr(n.targets[0],"id",None)=="DELIVERY_FAILURES")
    codes={"title_mismatch","editor_focus_lost","editor_busy","menu_open","ime_composing",
           "observer_error","reader_error","ticket_mismatch","alert_unchanged","input_changed",
           "editor_changed","receipt_error"}
    assert codes <= allowed.keys()
    for code in codes:
        value=re.search(r'case "'+code+r'":return (\d+);',worker)[1]
        assert f'{value}: "{code}"' in reader
    verify=worker[worker.index("// Post-submit only."):worker.index("    async Task<bool> AutoReply")]
    for action in ("SendInput(", "Press(", "PasteNotice(", "ClearOwnDraft("):
        assert action not in verify
    assert 'string code="window_changed"' not in worker
    ready=worker[worker.index("void EditorReady("):worker.index("async Task<bool> ClearOwnDraft(")]
    # FocusedControl itself rejects menu flags. Classify the menu first.
    assert ready.index("HasOpenMenu()") < ready.index("FocusedControl()")


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler")
def test_health_resets_only_after_fresh_reads(tmp_path):
    source = (ROOT/"desktop/app/Service.cs").read_text()
    logic = source[source.index("        if(fresh&&p.dry!=lastReading)"):source.index("        bool slow=")]
    driver = tmp_path/"Health.cs"
    driver.write_text('''
using System;
class Health {
    int misses,healthyReads,lastGroup,lastReading,good,lastSwitch,watched,seconds;
    class Progress {public int dry,target,at;}
    void Sample(string phase, string issue, int target, int reads, int expected){
        var p=new Progress{dry=reads,target=target,at=++seconds};
        bool fresh=true;
''' + logic + '''
        if(misses!=expected)throw new Exception("misses at "+seconds);
    }
    static void Main(){
        var h=new Health();
        h.Sample("listening","",4,1,0);
        h.Sample("defer","Q-no_section",4,1,1);
        foreach(string why in new[]{"Q-no_section","unstable","Q-not_group"})
            h.Sample("defer",why,250,1,1);
        h.Sample("defer","unstable",4,1,2);
        h.Sample("listening","",4,2,2);
        h.Sample("listening","",4,2,2);
        h.Sample("listening","",4,3,0);
    }
}''', "utf8")
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", driver],cwd=tmp_path,check=True)
    subprocess.run([tmp_path/"Health.exe"],cwd=tmp_path,check=True,timeout=15)
