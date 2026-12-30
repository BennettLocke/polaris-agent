#if LAB22
using System;
using System.Linq;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;

sealed partial class Observer {
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int x,y,right,bottom;}
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h,out Rect r);
    IntPtr popup;
    // The dropdown may be a separate owned window omitted by PrintWindow.
    // Verify its placement, process, client size and visible rectangle, then
    // capture only that rectangle in memory. No system-wide input or clipboard.
    IntPtr Overlay(Bitmap frame){
        Require(bound.Dpi==96,"请保持 B 的 100% 缩放。");
        var origin=new Point(0,0);
        Require(ClientToScreen(bound.Handle,ref origin),"窗口位置变化。");
        var owner=GetAncestor(WindowFromPoint(new Point(origin.X+175,origin.Y+120)),2);
        uint pid;
        Require(owner!=IntPtr.Zero&&GetWindowThreadProcessId(owner,out pid)!=0&&pid==bound.Pid,
            "搜索浮窗被遮挡。");
        int bottom=Math.Min(380,bound.H-10);
        if(owner!=bound.Handle){
            var pos=new Point(0,0);
            var r=new Rect();
            Require(ClientToScreen(owner,ref pos)&&GetClientRect(owner,out r)&&
                Math.Abs(pos.X-origin.X-76)<=18&&Math.Abs(pos.Y-origin.Y-54)<=18&&
                r.right>=385&&r.right<=445&&r.bottom>=172&&r.bottom<=bound.H-24,
                "未确认搜索浮窗边界。");
            bottom=Math.Min(405,pos.Y-origin.Y+r.bottom-6);
        }
        Rectangle crop=Rectangle.FromLTRB(81,63,389,bottom);
        Require(crop.Height>=150&&crop.Right<bound.W,"浮窗尺寸不符。");
        foreach(int y in Enumerable.Range(0,(crop.Height+7)/8))
            for(int x=crop.Left;x<crop.Right;x+=12){
                var p=new Point(origin.X+x,origin.Y+crop.Top+8*y);
                Require(GetAncestor(WindowFromPoint(p),2)==owner,"搜索浮窗有遮挡。");
            }
        using(var g=Graphics.FromImage(frame)){
            g.Clear(Color.White);
            g.CopyFromScreen(new Point(origin.X+crop.Left,origin.Y+crop.Top),crop.Location,crop.Size,
                             CopyPixelOperation.SourceCopy);
        }
        return owner;
    }
    // With no selected chat, pin the header pixels across S/F/Q. The search
    // field, focus, owned popup and exact result still have independent guards.
    bool SearchSame(Bitmap frame,bool bootstrap){
        return bootstrap?frame!=null&&title.SequenceEqual(Pixels(frame,head)):Same(frame);
    }
    async Task<Frame> SearchStep(int dest,char op,string state,bool bootstrap,IntPtr focus=default(IntPtr)){

        CheckObserver();CheckNow();
        using(var panel=op=='Q'?new Bitmap(390,405):null)
        using(var b=bound.Paint(3)){
            Require(SearchSame(b,bootstrap),"screen");
            if(panel!=null){
                // Compare the entire owned result area, including potential second matches.
                byte[] previous=null;
                var area=new Rectangle(81,63,308,342);
                for(int sample=0;sample<8;sample++){
                    await Task.Delay(sample==0?450:250);
                    CheckNow();
                    Require(Front()&&FocusedControl()==focus,"query-focus");
                    using(var latest=bound.Paint(3)){
                        Require(SearchSame(latest,bootstrap),"changed");
                        var owner=Overlay(panel);
                        // WeCom may create its dropdown after the first main-window frame.
                        if(popup==bound.Handle&&owner!=bound.Handle)previous=null;
                        else Require(popup==IntPtr.Zero||popup==owner,"owner");
                        popup=owner;
                        var pixels=Pixels(panel,area);
                        if(previous!=null&&pixels.SequenceEqual(previous)){
                            if(sample>=6)break;
                            var probe=await Call('q',active,dest,latest,false,panel);
                            CheckNow();
                            Require(Front()&&FocusedControl()==focus,"query-focus");
                            if(probe.state=="result"||probe.state=="multiple")break;
                        }
                        previous=pixels;
                    }
                    Require(sample<7,"unstable");
                }
                using(var latest=bound.Paint(3)){
                    Require(SearchSame(latest,bootstrap)&&Overlay(panel)==popup&&
                        previous.SequenceEqual(Pixels(panel,area)),"unstable");
                    using(var graphics=Graphics.FromImage(b))graphics.DrawImageUnscaled(latest,0,0);
                }
            }
            if(panel!=null)Require(Front()&&FocusedControl()==focus,"query-focus");
            var answer=await Call(op,active,dest,b,false,panel);
            CheckNow();
            if(panel!=null)Require(Front()&&FocusedControl()==focus,"query-focus");
            Require(answer.state==state||(op=='S'&&answer.state=="sidebar"),op+"-"+answer.state);
            Require(answer.group==active&&answer.dest==dest&&BoundsOf(answer.title)==head&&
                (bootstrap?answer.entry==null:BoundsOf(answer.entry)==entry),"identity");
            var box=BoundsOf(answer.guard);
            using(var fresh=op=='Q'?new Bitmap(390,405):null)
            using(var now=bound.Paint(3)){
                Require(SearchSame(now,bootstrap),"changed");
                if(fresh!=null){
                    var area=new Rectangle(81,63,308,342);
                    Require(Overlay(fresh)==popup&&Pixels(panel,area).SequenceEqual(Pixels(fresh,area)),"unstable");
                }
                var prev=Pixels(panel??b,box);var curr=Pixels(fresh??now,box);
                Require(op=='F'?SameEntry(prev,curr,box.Width):prev.SequenceEqual(curr),"unstable");
            }
            return answer;
        }
    }
    void ClickResult(Frame hit){
        var point=new Point(hit.x,hit.y);
        var zone=BoundsOf(hit.guard);
        Require(zone.Left>=132&&zone.Right<=389&&zone.Top>=90&&zone.Bottom<405&&
            zone.Contains(point)&&ClientToScreen(bound.Handle,ref point),"result");
        var hwnd=WindowFromPoint(point);
        uint pid;
        Require(popup!=IntPtr.Zero&&GetAncestor(hwnd,2)==popup&&GetWindowThreadProcessId(hwnd,out pid)!=0&&
            pid==bound.Pid&&ScreenToClient(hwnd,ref point)&&point.X>=0&&point.Y>=0,"hidden");
        var xy=new IntPtr((point.Y<<16)|point.X);
        CheckNow();
        IntPtr r;
        var a=SendMessageTimeout(hwnd,0x201,new IntPtr(1),xy,0x22,400,out r);
        var b=SendMessageTimeout(hwnd,0x202,IntPtr.Zero,xy,0x22,400,out r);
        Require(a!=IntPtr.Zero&&b!=IntPtr.Zero,"result-click");
    }
    bool WheelList(int step){
        if(!Quiet()||!Front()||chat.Left<205)return false;
        var p=new Point(148,Math.Min(352,chat.Bottom-30));
        if(!ClientToScreen(bound.Handle,ref p))return false;
        var hwnd=WindowFromPoint(p);
        uint pid;IntPtr result;
        if(hwnd==IntPtr.Zero||GetAncestor(hwnd,2)!=bound.Handle||GetWindowThreadProcessId(hwnd,out pid)==0||
           pid!=bound.Pid||!Quiet()||!Front()||WindowFromPoint(p)!=hwnd)return false;
        return SendMessageTimeout(hwnd,0x020A,new IntPtr(step<<16),new IntPtr((p.Y<<16)|(p.X&65535)),
                                  0x22,450,out result)!=IntPtr.Zero;
    }
    async Task SweepSidebar(){
        int steps=0,checkedPages=0;
        string why="";
        try{
            Update("listening","每 30 分钟补查会话列表");
            string prev="";
            for(int i=0;i<=12;i++){
                CheckNow();
                using(var b=bound.Paint(3)){
                    if(!Same(b))break;
                    Frame v=await Call('P',active,i,b);
                    if(v.state!="page"||String.IsNullOrEmpty(v.finger)||prev==v.finger)break;
                    prev=v.finger;
                    checkedPages++;
                    if(v.unread>0){why="unread";break;}
                }
                if(i==12||!WheelList(-240))break;
                steps++;
                await Task.Delay(470);
            }
        }catch(InvalidOperationException){why="changed";}
        {
            for(int i=0;i<steps;i++){
                if(!Quiet()||!Front()||!WheelList(240))break;
                await Task.Delay(115);
            }
            Lab.Log("sweep25",new{at=Lab.Now,checkedPages,steps,why});
        }
    }
    // C# 5 finally cannot await. Keep the reset bounded and independent of
    // the OCR pipe, including when a read times out or the worker drains.
    bool ResetSearch(){
        var point=new Point(134,38);
        if(bound==null||bound.Dpi!=96||head.Left<281||!ClickClientSafe(point))return false;
        var focus=FocusedControl();
        uint before=Lab.Tick(),when=unchecked((uint)Environment.TickCount);
        if(when==0||when==before)when=unchecked(before+1);
        var pos=Cursor.Position;
        var keys=ClearAttemptKeys(when,false).Concat(new[]{
            new Stroke(27,false,when),new Stroke(27,true,when)}).ToArray();
        if(!Front()||PhysicalInputPressed()||focus!=FocusedControl()||Lab.Tick()!=before)return false;
        uint sent=SendInput((uint)keys.Length,keys,Marshal.SizeOf(typeof(Stroke)));
        System.Threading.Thread.Sleep(90);
        return guard.RecordSyntheticInput(before,when,Lab.Tick(),pos,Cursor.Position,Now,"search-reset")
            &&sent==keys.Length;
    }
    async Task PasteSearch(IntPtr focus,string query){
        uint own=0;
        try{
            CheckNow();
            Require(FocusedControl()==focus,"query-focus");
            Clipboard.SetText(query,TextDataFormat.UnicodeText);
            own=GetClipboardSequenceNumber();
            CheckNow();
            Require(own!=0&&FocusedControl()==focus&&GetClipboardSequenceNumber()==own,"query-focus");
            Require(await SendSyntheticChordAsync(PasteKeys,"paste"),"paste");
            await Task.Delay(150);
            Require(Front()&&FocusedControl()==focus&&GetClipboardSequenceNumber()==own,"paste-focus");
        }catch(ExternalException){throw new InvalidOperationException("clipboard");}
        finally{ReleaseNoticeText(own);}
    }
    async Task SearchRoom(int dest,string query,bool bootstrap=false){
        if(dest<1||(dest>LastRoom&&dest!=250)||(bootstrap?active!=0||dest==250:active<1)||active>LastRoom||active==dest)return;
        if(dest<=4&&String.IsNullOrEmpty(query))query=GroupName(dest);
        else if(String.IsNullOrEmpty(query)||!System.Text.RegularExpressions.Regex.IsMatch(query,
            @"\A[\u3400-\u9fffA-Za-z0-9（）()【】· _—－\-&+]{1,14}\z"))return;
        string why="";int matches=0,chosen=0;bool direct=false,clean=false;
        try{
            Update("search",dest==250?"检查群聊分类，私聊跳过":"正在定位会话");
            CheckObserver();CheckNow();
            Require(ResetSearch(),"reset");
            var box=await SearchStep(dest,'S',"search_box",bootstrap);
            if(box.state=="sidebar"){
                var rect=BoundsOf(box.guard);
                var point=new Point(box.x,box.y);
                Require(!bootstrap&&dest!=250&&dest!=4&&rect.Left==100&&rect.Top>=66&&rect.Right<chat.Left
                    &&rect.Height>=26&&rect.Height<=40&&rect.Contains(point)&&point.X==150,"row");
                CheckNow();
                Require(Hit(point,0),"row-hidden");
                direct=true;chosen=1;matches=1;expected=dest;totals.switches++;
                Update("switch","已打开未读会话，正在确认群名");
                return;
            }
            Press(new Point(box.x,box.y),BoundsOf(box.guard),IntPtr.Zero);
            await Task.Delay(650);
            await SearchStep(dest,'F',"search_focus",bootstrap);
            var focus=FocusedControl();
            await PasteSearch(focus,query);
            popup=IntPtr.Zero;
            var hit=await SearchStep(dest,'Q',"result",bootstrap,focus);
            Require(dest!=250,"probe-only");
            matches=hit.matches;Require(matches==1&&FocusedControl()==focus,"no-unique-match");
            ClickResult(hit);chosen=1;
            expected=dest;
            totals.switches++;
            Update("switch","核对搜索结果标题");
        }catch(InvalidOperationException e){
            if(e.Message=="reader-timeout"||e.Message=="reader-eof")throw;
            why=System.Text.RegularExpressions.Regex.IsMatch(e.Message,@"\A[A-Za-z0-9_-]{1,35}\z")?e.Message:"search";
            if(why=="Q-multiple")matches=2;
            if(dest==250&&(why=="Q-registered"||why=="Q-not_group"))return;
            Update("defer","本次定位未完成，继续处理其他任务",why);
        }finally{
            try{clean=ResetSearch();}catch(InvalidOperationException){}
            Lab.Log("search23",new{at=Lab.Now,active,dest,why,matches,chosen,direct,clean});
        }
        // A handled OCR miss has already consumed this attempt in Python.
        if(chosen==0)await Call('U',active,dest,null);
    }
}
#endif
