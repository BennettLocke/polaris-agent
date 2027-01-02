using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Drawing;
using System.Windows.Forms;

// Reserve only once the draft has passed validation. Never recycle a notice reservation.
// No text or account data goes in this journal.
sealed class SendLedger {
    readonly string folder;
    string throttle {get{return Path.Combine(folder,"cooldown");}}
    public SendLedger(string path){folder=path;Directory.CreateDirectory(path);}
    static bool Valid(int g,string key){
        #if LAB22
        return g>=1&&g<=204&&key!=null
#else
        return g>=1&&g<=3&&key!=null
#endif
            &&Regex.IsMatch(key,@"\A[a-f0-9]{32}\z");
    }
    string Name(int g,string key,int attempt=0){
        return Path.Combine(folder,attempt>0?g+"-"+key+"-r"+attempt+".once":g+"-"+key+".once");
    }
    public bool Used(int g,string key,int attempt=0){return !Valid(g,key)||attempt<0||attempt>3||File.Exists(Name(g,key,attempt));}
#if LAB22
    // The server serializes reservations and applies each job's negotiated gap.
    public bool Cooling(){return false;}
    public void Cool(){}
#else
    public bool Cooling(){
        return File.Exists(throttle)&&(DateTime.UtcNow-File.GetLastWriteTimeUtc(throttle)).TotalSeconds<30;
    }
    public void Cool(){
        using(var f=new FileStream(throttle,FileMode.Create,FileAccess.Write,FileShare.Read)){
            f.WriteByte(1);f.Flush(true);
        }
    }
#endif
    public bool Take(int g,string key,int attempt=0){
        if(Used(g,key,attempt)||Cooling())return false;
        using(var f=new FileStream(Name(g,key,attempt),FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            f.WriteByte(1);f.Flush(true);
        }
        return true;
    }
#if !LAB22
    public void ReleaseUnsent(int g,string key,int attempt){
        if(Valid(g,key)&&attempt>=0&&attempt<=3)File.Delete(Name(g,key,attempt));
    }
#endif
    public static bool Test(){
        string dir=Path.Combine(Path.GetTempPath(),"polaris-ledger-"+Guid.NewGuid().ToString("N"));
        var a=new SendLedger(dir);
        string k=new string('b',32);
        try{
            if(a.Take(205,k)||a.Take(1,"invalid")||!a.Take(1,k)||new SendLedger(dir).Take(1,k))return false;
            if(!a.Used(1,k))return false;
            a.Cool();
#if !LAB22
            if(a.Take(2,k)||!a.Cooling())return false;
            File.SetLastWriteTimeUtc(a.throttle,DateTime.UtcNow.AddSeconds(-31));
#endif
            return !a.Cooling()&&a.Take(2,k)&&!a.Take(1,k);
        }finally{
            File.Delete(a.Name(1,k));File.Delete(a.Name(2,k));File.Delete(a.throttle);Directory.Delete(dir);
        }
    }
}

// This instance owns only its own marker. A previous unresolved delivery is never erased.
sealed class DeliveryAttempt {
    readonly string path;
    bool ownsMarker;
    public bool Submitted {get;private set;}
    readonly string job;
    public DeliveryAttempt(string pending,string ticket){
        path=pending;job=ticket;
        if(!System.Text.RegularExpressions.Regex.IsMatch(job??"", @"\A[a-f0-9]{32}\z"))
            throw new InvalidDataException("job_id");
    }
    static string Journal(string pending){return pending+".jobs";}
    public static void Validate(string pending){
        var folder=Journal(pending);
        Directory.CreateDirectory(folder);
        foreach(var file in Directory.GetFiles(folder)){
            var id=Path.GetFileName(file);
            if(!System.Text.RegularExpressions.Regex.IsMatch(id,@"\A[a-f0-9]{32}\z")||
                File.ReadAllText(file)!="job_id="+id)
                throw new InvalidDataException("ledger_corrupt");
        }
    }
    public bool Frozen(){
        return path!=null&&File.Exists(Path.Combine(Journal(path),job));
    }
    public void Isolate(){
        if(!ownsMarker||File.ReadAllText(path)!="job_id="+job)
            throw new InvalidDataException("ledger_corrupt");
        Directory.CreateDirectory(Journal(path));
        File.Move(path,Path.Combine(Journal(path),job));
        ownsMarker=false;
    }
    public void Freeze(){
        if(path==null||Frozen())return;
        if(!ownsMarker)Arm();
        Isolate();
    }
    public void Arm(){
        if(path==null)return;
        using(var marker=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.Read)){
            byte[] record=System.Text.Encoding.ASCII.GetBytes("job_id="+job);
            marker.Write(record,0,record.Length);marker.Flush(true);ownsMarker=true;
        }
    }
    public void Record(uint inserted,int length){
        // SendInput inserts in order. A lone Ctrl-down did not issue Return.
        Submitted=inserted>=(length==2?1:2);
    }
    void RemoveMarker(){
        if(!ownsMarker)return;
        if(File.ReadAllText(path)!="job_id="+job)throw new InvalidDataException("ledger_corrupt");
        File.Delete(path);ownsMarker=false;
    }
    public void Confirm(){if(!Submitted)throw new InvalidOperationException("not_submitted");RemoveMarker();}
    public async Task<bool> Abort(Action release,Func<Task<bool>> clear){
        if(Submitted)return false;
        RemoveMarker();
        release();
        return await clear();
    }
    public static string Reason(string cause){
        return cause=="D-draft"?"draft_ocr_mismatch":
            cause=="D-empty"?"draft_missing":cause=="D-size"?"editor_too_small":
            cause=="focus"||cause=="paste-focus"?"editor_focus_lost":cause;
    }
    public void LogVerification(int group,int source,int round,long elapsedMs,string code){
        Lab.Log("delivery",new{at=Lab.Now,g=group,source,action="verify",round,
            elapsedMs,reason=code,submitted=Submitted});
    }
    public static int FailureId(string code){
        switch(code){
            case "red_alert":return 11;
            case "editor_not_empty":return 12;
            case "window_changed":return 13;
            case "submit_timeout":return 14;
            case "editor_focus_lost":return 17;
            case "title_mismatch":return 18;
            case "editor_busy":return 19;
            case "menu_open":return 20;
            case "ime_composing":return 21;
            case "observer_error":return 22;
            case "reader_error":return 23;
            case "ticket_mismatch":return 24;
            case "alert_unchanged":return 25;
            case "input_changed":return 26;
            case "editor_changed":return 27;
            case "receipt_error":return 28;
            default:return 7;
        }
    }
    public static string VerificationCode(string state,string code){
        // Only known tags may leave the worker. Never log exception text.
        if(FailureId(code)!=7)return code;
        if(code=="reader-timeout"||code=="idle-timeout")return "submit_timeout";
        if(code=="input")return "input_changed";
        switch(state){
            case "title":return "title_mismatch";
            case "size": case "layout":return "editor_changed";
            case "busy":return "editor_not_empty";
            case "revoked": case "received":return "ticket_mismatch";
            case "expired":return "submit_timeout";
            default:return "reader_error";
        }
    }
    public static bool Test(){
        string file=Path.Combine(Path.GetTempPath(),"polaris-"+Guid.NewGuid().ToString("N")+".pending");
        try{
            if(VerificationCode("failed","red_alert")!="red_alert"||
               VerificationCode("private","secret")!="reader_error")return false;
            int released=0,cleared=0;
            Action release=()=>released++;
            Func<Task<bool>> clear=()=>Task.FromResult(++cleared>0);
            foreach(int length in new[]{2,4}){
                for(uint n=0;n<=length;n++){
                    var a=new DeliveryAttempt(file,new string('a',32));
                    a.Arm();a.Record(n,length);
                    bool submitted=length==2?n>0:n>1;
                    released=cleared=0;
                    if(a.Abort(release,clear).Result==submitted||File.Exists(file)!=submitted||
                        released!=(submitted?0:1)||cleared!=released)return false;
                    if(submitted){
                        new DeliveryAttempt(file,new string('a',32)).Abort(release,clear).Wait();
                        if(!File.Exists(file))return false;
                        a.Confirm();
                    }
                }
            }
            return Reason("D-draft")=="draft_ocr_mismatch"&&Reason("focus")=="editor_focus_lost";
        }finally{File.Delete(file);}
    }
}

sealed partial class Observer {
    readonly SendLedger ledger=new SendLedger(Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Polaris\Lab19Outbox"));
    // Windows INPUT has a union whose largest member is MOUSEINPUT (24/32 bytes).
    [StructLayout(LayoutKind.Sequential)] struct Stroke {
        public uint type;
        public Keyboard key;
        public Stroke(ushort vk,bool up,uint time){
            type=1;
            key=new Keyboard{vk=vk,flags=up?2U:0U,time=time};
        }
    }
    [StructLayout(LayoutKind.Sequential)] struct Keyboard {
        public ushort vk,scan;
        public uint flags,time;
        public UIntPtr extra,padding;
    }
    [DllImport("user32.dll")]static extern uint SendInput(uint count,Stroke[] keys,int size);
    // Match the Windows WeCom send preference. Unknown settings fail closed.
    static Stroke[] SendChord(string mode,uint time){
        var down=new Stroke(13,false,time);
        var up=new Stroke(13,true,time);
        if(String.IsNullOrEmpty(mode)||mode=="enter")return new[]{down,up};
        if(mode=="ctrl_enter")return new[]{new Stroke(17,false,time),down,up,new Stroke(17,true,time)};
        throw new InvalidOperationException("send_hotkey_invalid");
    }
    static bool CheckHotkeys(){
        try{SendChord("unknown",47);return false;}catch(InvalidOperationException){}
        return ImeIdle(0)&&ImeIdle(-1)&&!ImeIdle(2)&&!ImeIdle(-2)&&DeliveryAttempt.Test()&&Marshal.SizeOf(typeof(Stroke))==(IntPtr.Size==8?40:28)
            &&SendChord(null,47).Select(k=>(int)k.key.vk).SequenceEqual(new[]{13,13})
            &&SendChord("enter",47).Select(k=>k.key.flags).SequenceEqual(new uint[]{0,2})
            &&SendChord("ctrl_enter",47).Select(k=>(int)k.key.vk).SequenceEqual(new[]{17,13,13,17})
            &&SendChord("ctrl_enter",47).Select(k=>k.key.flags).SequenceEqual(new uint[]{0,0,2,2});
    }
    [DllImport("imm32.dll")] static extern IntPtr ImmGetContext(IntPtr window);
    [DllImport("imm32.dll")] static extern bool ImmReleaseContext(IntPtr window,IntPtr context);
    [DllImport("imm32.dll")] static extern int ImmGetCompositionStringW(IntPtr context,uint index,IntPtr buffer,uint size);
    [DllImport("imm32.dll")] static extern IntPtr ImmGetDefaultIMEWnd(IntPtr window);
    // Cross-process custom editors may not expose the composition context.
    // WM_IME_CONTROL: IMC_GETOPENSTATUS=5, IMC_SETOPENSTATUS=6.
    static bool ImeCommand(IntPtr ime,int command,int value,out IntPtr result){
        return SendMessageTimeout(ime,0x0283,new IntPtr(command),new IntPtr(value),0x22,250,out result)!=IntPtr.Zero;
    }
    static void PauseIme(IntPtr editor,ref IntPtr restore){
        var ime=ImmGetDefaultIMEWnd(editor);
        if(ime==IntPtr.Zero)return;
        IntPtr open;
        Require(ImeCommand(ime,5,0,out open),"ime_status");
        if(open==IntPtr.Zero)return;
        restore=ime;
        Require(ImeCommand(ime,6,0,out open)&&ImeCommand(ime,5,0,out open)&&open==IntPtr.Zero,"ime_busy");
    }
    static void RestoreIme(IntPtr editor,IntPtr restoreIme){
        if(restoreIme!=IntPtr.Zero&&ImmGetDefaultIMEWnd(editor)==restoreIme){
            IntPtr ignored;
            ImeCommand(restoreIme,6,1,out ignored);
        }
    }
    static bool ImeIdle(int bytes){return bytes==0||bytes==-1;} // empty or IMM_ERROR_NODATA
    void EditorReady(IntPtr editor){
        CheckNow();
        Require(!HasOpenMenu(),"menu_open");
        try{Require(editor!=IntPtr.Zero&&editor==FocusedControl(),"focus");}
        catch(InvalidOperationException){throw new InvalidOperationException("editor_focus_lost");}
        Require(GetAsyncKeyState(13)>=0,"editor_busy");
        // Never commit or cancel an in-progress composition, or use Escape on WeWorkWindow.
        var context=ImmGetContext(editor);
        if(context!=IntPtr.Zero){
            try{
                int bytes=ImmGetCompositionStringW(context,8,IntPtr.Zero,0);
                Require(ImeIdle(bytes),"ime_composing");
            }finally{ImmReleaseContext(editor,context);}
        }
    }
    async Task<bool> ClearOwnDraft(IntPtr editor,byte[] snapshot){
        if(snapshot==null)return false;
        if(await TryClearOwnDraft(editor,snapshot))return true;
        // Recheck focus, title and the original pixels before any retry.
        await Task.Delay(160);
        return await TryClearOwnDraft(editor,snapshot);
    }
    async Task<bool> TryClearOwnDraft(IntPtr editor,byte[] snapshot){
        EditorReady(editor);
        using(var b=bound.Paint(3)){
            if(Same(b,false))return true;
            if(b==null||!title.SequenceEqual(Pixels(b,head))||
                !SameEntry(snapshot,Pixels(b,entry),entry.Width))return false;
        }
#if LAB22
        if(editor==bound.Handle){
            // A custom search field and the composer may share their HWND.
            // Re-anchor to the draft and verify it again after the click.
            if(!EditorIdle()||!ClickClientSafe(new Point(entry.Left+42,entry.Top+23)))return false;
            await Task.Delay(55);
            if(!EditorIdle()||!ComposerFocus(editor,entry))return false;
            using(var fresh=bound.Paint(3)){
                if(fresh==null)return false;
                var proof=await Call('H',active,9,fresh);
                if(proof.state!="busy"||proof.group!=active||proof.layoutMask!=15||
                    BoundsOf(proof.title)!=head||BoundsOf(proof.entry)!=entry)return false;
            }
            using(var now=bound.Paint(3))
                if(now==null||!title.SequenceEqual(Pixels(now,head))||
                   !SameEntry(snapshot,Pixels(now,entry),entry.Width))return false;
        }
#endif
        uint before=Lab.Tick(),when=unchecked((uint)Environment.TickCount);
        var pos=Cursor.Position;
        if(when==0||when==before)return false;
        var keys=new[]{new Stroke(17,false,when),new Stroke(65,false,when),new Stroke(65,true,when),
            new Stroke(17,true,when),new Stroke(8,false,when),new Stroke(8,true,when)};
        EditorReady(editor);
#if LAB22
        if(!ComposerFocus(editor,entry,true))return false;
#endif
        if(before!=Lab.Tick())return false;
        uint written=SendInput(6,keys,Marshal.SizeOf(typeof(Stroke)));
#if LAB22
        ReleasePartial(keys,written);
#endif
        if(written!=6)return false;
        await Task.Delay(160);
        if(!guard.RecordSyntheticInput(before,when,Lab.Tick(),pos,Cursor.Position,Now,"draft-clear"))return false;
        EditorReady(editor);
        using(var b=bound.Paint(3))return Same(b,false);
    }
    void Audit(Frame v,string action,string cause="",bool submitted=false,bool cleared=false){
        string reason=DeliveryAttempt.Reason(cause);
        Lab.Log("delivery",new{at=Lab.Now,g=v.group,action,cause,reason,submitted,cleared,stock=v.stock,source=v.source,judge=v.judge,
#if LAB21
            v.kbId,v.kbRev,
#endif
            id=v.ticket.Substring(0,12),latency=v.latency});
    }
    void CheckNow(){
        Safe();
        Require(Quiet()&&Front(),"input");
    }
    static bool CheckChat(Frame v){
#if LAB22
        return v.source==6||v.source==9;
#else
        return true;
#endif
    }
    void ChatSame(System.Drawing.Bitmap b,Frame v){
        Require(b!=null&&title.SequenceEqual(Pixels(b,head))&&
                (!CheckChat(v)||body.SequenceEqual(Pixels(b,chat))),"changed");
    }
    void Press(Point point,Rectangle guardBox,IntPtr focus){
        CheckNow();
        Require(guardBox.Contains(point)&&ClientToScreen(bound.Handle,ref point),"point");
        var hwnd=WindowFromPoint(point);
        uint pid;
        Require(hwnd!=IntPtr.Zero&&GetAncestor(hwnd,2)==bound.Handle&&GetWindowThreadProcessId(hwnd,out pid)!=0
            &&pid==bound.Pid&&ScreenToClient(hwnd,ref point)&&point.X>=0&&point.Y>=0,"occluded");
        if(focus!=IntPtr.Zero)Require(focus==FocusedControl(),"focus");
        IntPtr result;
        var xy=new IntPtr((point.Y<<16)|(point.X&65535));
        CheckNow();
        var down=SendMessageTimeout(hwnd,0x201,new IntPtr(1),xy,0x22,400,out result);
        var up=SendMessageTimeout(hwnd,0x202,IntPtr.Zero,xy,0x22,400,out result);
        Require(down!=IntPtr.Zero&&up!=IntPtr.Zero,"click");
    }
    async Task<Frame> Inspect(Frame v,char op){
        CheckObserver();CheckNow();
        using(var b=bound.Paint(3)){
            ChatSame(b,v);
            var result=await Call(op,active,0,b);
            if(op=='D' && result.state=="draft" && Regex.IsMatch(result.vCode??"",
                @"\A(?:(?:no_ink|bottom|height|margin|overlay|short|edge|mismatch):[0-9]{1,4}:[DHA.|x""]{0,16}|ocr_low:[0-9]{1,4}:b[0-9]{1,4}=[01]\.[0-9]{2})\z"))
                Lab.Log("delivery",new{at=Lab.Now,g=active,action="draft-check",
                    reason="draft_ocr_mismatch",detail=result.vCode});
            await WaitForIdle(Now+10000,"inspect-input");
            CheckNow();
            Require(result.state==(op=='E'?"blank":"ready"),op+"-"+result.state);
            Require(result.group==active&&result.ticket==v.ticket&&BoundsOf(result.title)==head&&
                BoundsOf(result.entry)==entry,"identity");
            Require(BoundsOf(result.guard)==entry,"entry");
            byte[] captured=Pixels(b,entry);
            if(op=='E')Require(SameEntry(blank,captured,entry.Width),"draft");
            using(var latest=bound.Paint(3)){
                ChatSame(latest,v);
                Require(SameEntry(captured,Pixels(latest,entry),entry.Width),"edited");
            }
            return result;
        }
    }
    bool CurrentSource(Frame v){
#if LAB22
        if(v.source==10)return PurchaseFormat.Qianniu(v.reply,v.group);
        if(v.source==9)return PurchaseFormat.ChannelReply(v.reply,v.group);
        if(v.source==8)return PurchaseFormat.WorkReminder(v.reply,v.group);
        if(v.source==7)return PurchaseFormat.CenterCard(v.reply,v.group);
        return v.source==5||(v.source==6&&PurchaseFormat.Duty(v.reply,v.group));
#else
#if LAB21
        if(v.source==4){
            if(v.kbRev<1||String.IsNullOrEmpty(v.kbId)||String.IsNullOrEmpty(v.kbHash))return false;
            try{return Lab.Digest(Path.Combine(Lab.Run,"knowledge211-cache.json"))==v.kbHash;}
            catch(IOException){return false;}
        }
#endif
        return v.source==1;
#endif
    }
    bool HotkeyHeld(){return GetAsyncKeyState(13)<0||GetAsyncKeyState(17)<0;}
    async Task WaitForIdle(long deadline,string reason){
        bool waiting=false;
        while(Now<deadline){
            if(Quiet()&&guard.SendIdle(Now)){
                if(waiting)Lab.Log("input",new{at=Lab.Now,action="send-resume",reason,active});
                return;
            }
            if(!waiting){
                waiting=true;
                Update("defer","键鼠操作中，静置后自动复核",reason);
                Lab.Log("input",new{at=Lab.Now,action="send-wait",reason,active});
            }
#if LAB22
            Require(Front(),"window_changed");
#endif
            await Task.Delay(200);
        }
        throw new InvalidOperationException("idle-timeout");
    }
#if LAB22
    async Task<bool> RecoverDraft(Frame v,IntPtr editor,byte[] draft){
        try{
            if(!Front())await RecoverForegroundDedicated();
            CheckObserver();CheckNow();
            using(var b=bound.Paint(3)){
                Require(b!=null&&title.SequenceEqual(Pixels(b,head)),"window_changed");
                var check=await Call('H',v.group,9,b);
                if(check.state=="clean"&&check.group==v.group&&check.layoutMask==15&&
                    BoundsOf(check.title)==head&&BoundsOf(check.entry)==entry){
                    using(var now=bound.Paint(3))return Front()&&Same(now,false);
                }
            }
            // Only clear a known draft in its original editor. A missing
            // snapshot requires a fresh, room-bound editor recovery later.
            return draft!=null&&await ClearOwnDraft(editor,draft);
        }catch(InvalidOperationException){return false;}
    }
    async Task<bool> IsolateDelivery(Frame v,DeliveryAttempt delivery,string cause){
        try{
            int reason=DeliveryAttempt.FailureId(cause);
            var ack=await Call('X',v.group,reason,null);
            Require(ack.state=="isolated"&&ack.ticket==v.ticket&&ack.group==v.group,"isolation");
            // The acknowledged ticket is permanently frozen before another
            // transaction can start. UI recovery belongs to the next sample.
            delivery.Isolate();
            return cause!="send_keys_partial"||!HotkeyHeld();
        }catch(Exception){return false;}
    }
#endif
    // Post-submit only. Re-sample pixels and focus, never input or receipt RPCs.
    void VerificationObserver(){
        try{CheckObserver();}
        catch(OperationCanceledException){throw;}
        catch(Exception){throw new InvalidOperationException("observer_error");}
    }
    async Task<Bitmap> VerificationFrame(IntPtr editor,long deadline){
        for(int attempt=0;;attempt++){
            VerificationObserver();
            try{
                // Avoid triggering a five-second human-input hold on a foreground flash.
                Require(Front(),"window_changed");
                EditorReady(editor);
                var frame=bound.Paint(3);
                try{
                    Require(frame!=null,"window_changed");
                    Require(title.SequenceEqual(Pixels(frame,head)),"title_mismatch");
                    return frame;
                }catch{if(frame!=null)frame.Dispose();throw;}
            }catch(InvalidOperationException e){
                if((e.Message!="window_changed"&&e.Message!="editor_focus_lost"&&e.Message!="title_mismatch")||
                    attempt>=2||Now+160>=deadline)throw;
            }
            await Task.Delay(160);
        }
    }
    async Task<bool> AutoReply(Frame v){
#if LAB22
        int attempt=0;
        if(v.group!=active)return false;
        if(v.ambiguous!=0||ledger.Used(active,v.ticket,attempt)){
            await ReportFault(15);
            return false;
        }
        // ForRoom enforces 请勿备货 in test rooms and numbered ERP cards in supplier rooms.
        if(!CurrentSource(v)||v.fresh!=0||(v.source==5&&!PurchaseFormat.ForRoom(v.reply,active))){
            await ReportFault(5);
            return false;
        }
#else
        if(v.group!=active||!CurrentSource(v)||v.preview!=2||v.withdrawn!=0||v.badgeCheck!=0||
           v.openGaps!=0||v.possible!=0||v.fresh!=0||(v.judge!=2&&v.judge!=3)||
           v.reply==null||!Regex.IsMatch(v.reply,@"\A[\u3400-\u9fff，。！？、～]{6,40}\z")
           ||ledger.Used(active,v.ticket)||ledger.Cooling())return false;
#endif
        Exception failure;
        long deadline=0;
        bool granted=false,reserved=false;
        string verifyFailure=null;
        bool typed=false;
        IntPtr editor=IntPtr.Zero,restoreIme=IntPtr.Zero;
        byte[] draft=null;
#if !LAB22
        int attempt=0;
#endif
#if UNIFIED
        var delivery=new DeliveryAttempt(Service28.Pending,v.ticket);
        try{
            DeliveryAttempt.Validate(Service28.Pending);
            if(delivery.Frozen()){await ReportFault(15);return false;}
        }catch(Exception){throw new OperationCanceledException();}
#else
        var delivery=new DeliveryAttempt(null,v.ticket);
#endif
        try{
#if LAB22
            Require(SelectionLive()&&selectedTicket==v.ticket,"focus");
            if(HasOpenMenu()){DismissOpenMenuSafe();await Task.Delay(60);}
            // Paste preflight does not consume a reservation.
            if(v.reply.Contains("\n")&&!NoticeInputReady()){
                Update("guarded","剪贴板被占用，等待释放后自动继续。任务尚未领取。","clip-busy");
                throw new InvalidOperationException("clip-busy");
            }
#endif
            string mode=Environment.GetEnvironmentVariable("POLARIS_WECOM_SEND_HOTKEY");
            SendChord(mode,1);
            long beforeDeadline=Now+18000;
            await WaitForIdle(beforeDeadline,"before-draft");
            var empty=await Inspect(v,'E');
#if LAB22
            Require(SelectionLive(),"focus");
#endif
            Press(new Point(empty.x,empty.y),entry,IntPtr.Zero);
            await Task.Delay(260);
            await WaitForIdle(beforeDeadline,"before-reserve");
            CheckObserver();CheckNow();
            editor=FocusedControl();
            EditorReady(editor);
            PauseIme(editor,ref restoreIme);
            EditorReady(editor);
            using(var b=bound.Paint(3))Require(Same(b,CheckChat(v)),"changed");
#if LAB22
            Require(CurrentSource(v)&&ComposerFocus(editor,entry),"focus");
#else
            if(!CurrentSource(v)||!ledger.Take(active,v.ticket))return false;
#endif
            typed=true;Audit(v,"draft-start");
#if LAB22
            if(v.reply.Contains("\n"))await PasteNotice(editor,v.reply,v.source);
            else
#endif
            foreach(char c in v.reply){
                await WaitForIdle(beforeDeadline,"typing-input");
                CheckNow();
                IntPtr result;
                Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x102,new IntPtr(c),new IntPtr(1),
                    0x22,400,out result)!=IntPtr.Zero,"focus");
            }
            await Task.Delay(395);
            await WaitForIdle(beforeDeadline,"before-check");
            EditorReady(editor);
            using(var b=bound.Paint(3)){
                Require(b!=null&&title.SequenceEqual(Pixels(b,head)),"title");
                draft=Pixels(b,entry);
            }
            var draftCheck=await Inspect(v,'D');
            await WaitForIdle(beforeDeadline,"before-grant");
            CheckObserver();EditorReady(editor);
            Require(CurrentSource(v),"revoked");
#if LAB22
            reserved=true; // Treat a racing CreateNew conflict as a permanent freeze.
            Require(ledger.Take(active,v.ticket,attempt),"ledger-conflict");
            delivery.Arm();
            granted=true; // The request can commit even if its response is lost.
            var grant=await Call('G',active,0,null);
            if(grant.state=="revoked"||grant.state=="expired")granted=false;
            Require(grant.state=="authorized"&&grant.group==active&&grant.ticket==v.ticket,"grant-revoked");
#endif
            granted=true;
            ledger.Cool();
            uint before=Lab.Tick(),when=unchecked((uint)Environment.TickCount);
            if(when==0||when==before)when=unchecked(before+1);
            var pos=Cursor.Position;
            var keys=SendChord(mode,when);
            uint sent=SendInput((uint)keys.Length,keys,Marshal.SizeOf(typeof(Stroke)));
            if(!delivery.Submitted)delivery.Record(sent,keys.Length);
            if(sent>0&&sent<keys.Length){
                // Release only keys whose down event was actually inserted.
                var ups=keys.Skip((int)sent).Where(k=>k.key.flags==2&&(k.key.vk==17||delivery.Submitted)).ToArray();
                if(ups.Length>0)SendInput((uint)ups.Length,ups,Marshal.SizeOf(typeof(Stroke)));
            }
            Require(sent==keys.Length,"send_keys_partial");
            Audit(v,"submit","",true);
            await Task.Delay(80);
            deadline=Now+6000;
            if(!guard.RecordSyntheticInput(before,when,Lab.Tick(),pos,Cursor.Position,Now,"send")){
                Audit(v,"wait-idle","send-input",true);
                deadline=Now+12000;
                while(!Quiet()&&Now<deadline-2000){
                    Require(Front(),"window_changed");
                    Require(!HasOpenMenu(),"menu_open");
                    try{Require(FocusedControl()==editor,"editor_focus_lost");}
                    catch(InvalidOperationException){throw new InvalidOperationException("editor_focus_lost");}
                    await Task.Delay(150);
                }
            }
            preview="";Update("verifying","已触发发送，正在核对输入框和失败标记");
            // A mark first visible on V needs one more independently guarded frame.
            int busyFrames=0,editorRetries=0;
            for(int i=0;i<3;i++){
                await Task.Delay(i==0?(editorRetries>0?160:busyFrames==0?450:180):i==1?900:250);
                var timer=System.Diagnostics.Stopwatch.StartNew();
                string code="reader_error";
                try{
                    using(var b=await VerificationFrame(editor,deadline)){
                        Require(Now<deadline,"submit_timeout");
#if LAB22
                        var check=i==0?await Call('H',active,10,b):await Call('V',active,0,b);
#else
                        if(i==0)continue;
                        var check=await Call('V',active,0,b);
#endif
                        Require(Now<deadline,"submit_timeout");
                        VerificationObserver();
                        Require(Front(),"window_changed");
                        EditorReady(editor);
#if LAB22
                        if(i==0&&editorRetries==0&&check.state=="busy"&&busyFrames<2&&Now+180<deadline){
                            busyFrames++;
                            code="observing";
                            i--;
                            continue;
                        }
                        if(check.state=="layout"||check.state=="size"||i==0&&check.state=="clean"&&check.layoutMask!=15){
                            Lab.Log("editor-check",new{at=Lab.Now,g=active,round=i+1,retry=editorRetries,
                                branch=check.state=="size"?"size":"layout",mask=check.layoutMask,
                                before=Edges(entry),draft=Edges(BoundsOf(draftCheck.entry))});
                            throw new InvalidOperationException("editor_changed");
                        }
#endif
                        if(!(i==0?check.state=="clean":check.state=="received"||i==1&&check.state=="resample"))
                            throw new InvalidOperationException(DeliveryAttempt.VerificationCode(check.state,check.vCode));
                        Require(check.group==active&&check.ticket==v.ticket,"ticket_mismatch");
                        Require(BoundsOf(check.title)==head,"title_mismatch");
                        var observed=BoundsOf(check.entry);
                        using(var latest=bound.Paint(3)){
                            Require(latest!=null,"window_changed");
                            Require(title.SequenceEqual(Pixels(latest,head)),"title_mismatch");
                            int changed;int[] diff;
                            bool matches=SameEntry(blank,Pixels(latest,entry),entry.Width,out changed,out diff);
                            // The title was checked above. Compare only against the original blank.
                            string branch=observed!=entry?"rect_mismatch":!matches?"pixel_mismatch":null;
#if LAB22
                            if(branch!=null||i==0&&editorRetries>0){
                                // Probe this exact bitmap without modifying the H/V red-mark samples.
                                Frame probe=null;
                                try{
                                    if(Now<deadline)probe=await Call('H',active,13,latest);
                                    if(branch==null&&(probe==null||probe.state!="geometry"||probe.layoutMask!=15||
                                        probe.entry==null||BoundsOf(probe.entry)!=entry))branch="rect_mismatch";
                                }finally{
                                    Lab.Log("editor-check",new{at=Lab.Now,g=active,round=i+1,retry=editorRetries,
                                        branch=branch??"matched",before=Edges(entry),draft=Edges(BoundsOf(draftCheck.entry)),
                                        observed=Edges(observed),mask=check.layoutMask,changed,diff,
                                        latest=probe==null||probe.state!="geometry"?null:probe.entry,
                                        latestMask=probe==null?-1:probe.layoutMask});
                                }
                                Require(Now<deadline,"submit_timeout");
                                VerificationObserver();
                                Require(Front(),"window_changed");
                                EditorReady(editor);
                                if(branch!=null&&i==0&&check.layoutMask==15&&check.retryClear&&
                                   editorRetries<2&&Now+160<deadline){
                                    editorRetries++;
                                    code="observing";
                                    i--;
                                    continue;
                                }
                            }
#endif
                            Require(branch==null,"editor_changed");
                        }
                        if(i==0||check.state=="resample"){code="observing";continue;}
#if LAB22
                        code="receipt_error";
                        var ack=await Call('X',active,8,null);
                        Require(ack.state=="confirmed"&&ack.group==active&&ack.ticket==v.ticket,code);
#endif
                        code="received";
                        ledger.Cool();Audit(v,"confirmed","",true);
                        delivery.Confirm();
                        Update("sent","已提交，输入框已清空且未见失败标记");return true;
                    }
                }catch(Exception e){
                    if(code!="receipt_error")
                        code=DeliveryAttempt.VerificationCode(null,e is InvalidOperationException?e.Message:null);
                    verifyFailure=code;
                    throw;
                }finally{
                    delivery.LogVerification(v.group,v.source,i+1,timer.ElapsedMilliseconds,code);
                }
            }
            throw new InvalidOperationException("submit_timeout");
        }catch(Exception error){failure=error;}
        finally{
            RestoreIme(editor,restoreIme);
        }
        preview="";
        bool submitted=delivery.Submitted,cleared=false;
        if(!submitted&&typed&&!granted){
#if LAB22
            cleared=await RecoverDraft(v,editor,draft);
#else
            try{
                cleared=await delivery.Abort(()=>ledger.ReleaseUnsent(active,v.ticket,attempt),
                    ()=>ClearOwnDraft(editor,draft));
            }catch(InvalidOperationException){}
#endif
        }
        string cause=verifyFailure??(failure is InvalidOperationException&&failure.Message.Length<=32?failure.Message:failure.GetType().Name);
        if(submitted&&(cause=="idle-timeout"||cause=="reader-timeout"))cause="submit_timeout";
        Audit(v,submitted?"uncertain":typed?"draft-stop":"defer",cause,submitted,cleared);
        if(failure is OperationCanceledException)throw failure;
#if LAB22
        if(granted){
            if(await IsolateDelivery(v,delivery,cause)){
                Audit(v,"isolated",cause,submitted,false);
                Update("listening","本单已隔离待核对，继续处理其他任务");
                return true;
            }
            throw new OperationCanceledException();
        }
        if(reserved||typed&&!cleared){
            try{delivery.Freeze();}catch(Exception){throw new OperationCanceledException();}
            await ReportFault(reserved?15:6);
        }else await ReportFault(5);
        if(failure is UnauthorizedAccessException)throw new OperationCanceledException();
        if(reserved&&failure is IOException)return true;
#endif
        if(!submitted&&failure is InvalidOperationException&&
            (cause=="input"||cause=="idle-timeout"||cause=="paste-input")){
            Update("defer","键鼠操作中，静置后重新核对任务",cause);
            await Task.Delay(500);
            return true;
        }
        Update("guarded",submitted?"未确认发送，请核对通知记录":typed?
            (cleared?"草稿已清空，继续处理队列":"草稿未清空，等待输入框复查"):"画面变化，暂缓发送");
        if(submitted)throw new OperationCanceledException();
        if(!(failure is InvalidOperationException))throw failure;
        await Task.Delay(1400);
        return true;
    }
}
