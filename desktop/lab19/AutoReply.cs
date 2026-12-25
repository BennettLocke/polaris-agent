using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Drawing;
using System.Windows.Forms;

// A reservation is permanent even when the client cannot tell us what happened.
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
    public bool Cooling(){
        return File.Exists(throttle)&&(DateTime.UtcNow-File.GetLastWriteTimeUtc(throttle)).TotalSeconds<30;
    }
    public void Cool(){
        using(var f=new FileStream(throttle,FileMode.Create,FileAccess.Write,FileShare.Read)){
            f.WriteByte(1);f.Flush(true);
        }
    }
    public bool Take(int g,string key,int attempt=0){
        if(Used(g,key,attempt)||Cooling())return false;
        using(var f=new FileStream(Name(g,key,attempt),FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            f.WriteByte(1);f.Flush(true);
        }
        return true;
    }
    public static bool Test(){
        string dir=Path.Combine(Path.GetTempPath(),"polaris-ledger-"+Guid.NewGuid().ToString("N"));
        var a=new SendLedger(dir);
        string k=new string('b',32);
        try{
            if(a.Take(205,k)||a.Take(1,"invalid")||!a.Take(1,k)||new SendLedger(dir).Take(1,k))return false;
            a.Cool();
            if(a.Take(2,k)||!a.Cooling())return false;
            File.SetLastWriteTimeUtc(a.throttle,DateTime.UtcNow.AddSeconds(-31));
            return !a.Cooling()&&a.Take(2,k)&&!a.Take(1,k);
        }finally{
            File.Delete(a.Name(1,k));File.Delete(a.Name(2,k));File.Delete(a.throttle);Directory.Delete(dir);
        }
    }
}

sealed partial class Observer {
    readonly SendLedger ledger=new SendLedger(Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Polaris\Lab19Outbox"));
    void Audit(Frame v,string action,string cause=""){
        Lab.Log("delivery",new{at=Lab.Now,g=v.group,action,cause,stock=v.stock,source=v.source,judge=v.judge,
#if LAB21
            v.kbId,v.kbRev,
#endif
            id=v.ticket.Substring(0,12),latency=v.latency});
    }
    void CheckNow(){
        Safe();
        Require(Quiet()&&Front(),"input");
    }
    void ChatSame(System.Drawing.Bitmap b){
        Require(b!=null&&title.SequenceEqual(Pixels(b,head))&&body.SequenceEqual(Pixels(b,chat)),"changed");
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
            ChatSame(b);
            var result=await Call(op,active,0,b);
            CheckNow();
            Require(result.state==(op=='E'?"blank":"ready"),op+"-"+result.state);
            Require(result.group==active&&result.ticket==v.ticket&&BoundsOf(result.title)==head&&
                BoundsOf(result.entry)==entry,"identity");
            var zone=BoundsOf(result.guard);
            Require(op=='E'?zone==entry:zone.Top>=entry.Bottom-9&&zone.Left>=entry.Right-115
                &&zone.Width<=110&&zone.Height<=42,"button");
            byte[] captured=Pixels(b,entry);
            if(op=='E')Require(SameEntry(blank,captured,entry.Width),"draft");
            using(var latest=bound.Paint(3)){
                ChatSame(latest);
                Require(SameEntry(captured,Pixels(latest,entry),entry.Width),"edited");
                if(op=='D')Require(Pixels(b,zone).SequenceEqual(Pixels(latest,zone)),"button");
            }
            return result;
        }
    }
    bool CurrentSource(Frame v){
#if LAB22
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
    async Task<bool> AutoReply(Frame v){
#if LAB22
        int attempt=v.ambiguous>0?Math.Min(3,Math.Max(1,v.retry)):0;
        // The original three rooms require 请勿备货. A verified supplier accepts only a numbered ERP card.
        if(v.group!=active||!CurrentSource(v)||v.fresh!=0||(v.source==5&&!PurchaseFormat.ForRoom(v.reply,active))
           ||ledger.Used(active,v.ticket,attempt)||ledger.Cooling())return false;
#else
        if(v.group!=active||!CurrentSource(v)||v.preview!=2||v.withdrawn!=0||v.badgeCheck!=0||
           v.openGaps!=0||v.possible!=0||v.fresh!=0||(v.judge!=2&&v.judge!=3)||
           v.reply==null||!Regex.IsMatch(v.reply,@"\A[\u3400-\u9fff，。！？、～]{6,40}\z")
           ||ledger.Used(active,v.ticket)||ledger.Cooling())return false;
#endif
        bool typed=false,submitted=false;
#if LAB22
        bool revoked=false,reportAmbiguous=false;
#endif
        try{
#if LAB22
            if(!Front())await RecoverForegroundDedicated();
            if(HasOpenMenu()){DismissOpenMenuSafe();await Task.Delay(60);}
            // Retry only the preflight, never a message or a send click.
            if(v.reply.Contains("\n")&&!NoticeInputReady()){
                Update("guarded","剪贴板被占用，等待释放后自动继续。任务尚未领取。","clip-busy");
                await Task.Delay(1800);
                return true;
            }
#endif
            var empty=await Inspect(v,'E');
            Press(new Point(empty.x,empty.y),entry,IntPtr.Zero);
            await Task.Delay(260);
            CheckObserver();CheckNow();
            var editor=FocusedControl();
            using(var b=bound.Paint(3))Require(Same(b),"changed");
#if LAB22
            if(!CurrentSource(v)||!ledger.Take(active,v.ticket,attempt))return false;
#else
            if(!CurrentSource(v)||!ledger.Take(active,v.ticket))return false;
#endif
#if UNIFIED
            File.WriteAllText(Service28.Pending,"reserved");
#endif
            typed=true;Audit(v,"reserved");
#if LAB22
            if(v.reply.Contains("\n"))await PasteNotice(editor,v.reply,v.source);
            else
#endif
            foreach(char c in v.reply){
                CheckNow();
                IntPtr result;
                Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x102,new IntPtr(c),new IntPtr(1),
                    0x22,400,out result)!=IntPtr.Zero,"focus");
            }
            await Task.Delay(395);
            var ready=await Inspect(v,'D');
            CheckObserver();CheckNow();
            Require(editor==FocusedControl(),"focus");
            Require(CurrentSource(v),"revoked");
            ledger.Cool();
            Audit(v,"submit");
            submitted=true;
            Press(new Point(ready.x,ready.y),BoundsOf(ready.guard),editor);
            preview="";Update("verifying","已点击发送，正在核对本群右侧气泡");
#if LAB22
            for(int i=0;i<4;i++){
#else
            for(int i=0;i<3;i++){
#endif
                await Task.Delay(900);
                CheckNow();
                using(var b=bound.Paint(3)){
                    Require(b!=null,"screen");
                    if(!title.SequenceEqual(Pixels(b,head)))throw new InvalidOperationException("title");
                    if(body.SequenceEqual(Pixels(b,chat)))continue;
                    var check=await Call('V',active,0,b);
                    if(check.state=="received"&&check.group==active&&check.ticket==v.ticket){
                        ledger.Cool();Audit(v,"confirmed");
#if UNIFIED
                        File.Delete(Service28.Pending);
#endif
                        Update("sent","已自动发送，本群右侧气泡已核对");return true;
                    }
                    Require(check.state=="busy"||check.state=="missing","V-"+check.state);
                }
            }
            throw new InvalidOperationException("no-receipt");
        }catch(OperationCanceledException){throw;}
        catch(InvalidOperationException e){
            preview="";
            Audit(v,submitted?"uncertain":typed?"draft-stop":"defer",e.Message.Length<=32?e.Message:"guard");
#if LAB22
            if(submitted&&(v.source==5||v.source==8||v.source==9)){
                reportAmbiguous=true;
            }
            if(!submitted&&typed&&(e.Message=="D-revoked"||e.Message=="D-size"||e.Message=="D-draft")&&(v.source==5||v.source==7||v.source==8||v.source==9)&&v.reply.Contains("\n")){
                revoked=true;
            }
#endif
            Update("guarded",submitted?"结果待核对，将自动回读气泡":typed?"草稿已保留，不再发送":"画面变化，暂缓发送");
        }
#if LAB22
        if(reportAmbiguous){try{await ReportFault(4);}catch{}}
        if(revoked)Update("guarded","授权已撤销，保留草稿待人工核对");
#endif
        await Task.Delay(1400);
        return true;
    }
}
