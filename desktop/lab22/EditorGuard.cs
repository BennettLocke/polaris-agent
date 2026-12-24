#if LAB22
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Windows.Forms;

static class WindowRestorePlan {
    public static bool NeedsSizeOrMove(Rectangle winRect,Rectangle workArea){
        if(workArea.Width<=0||workArea.Height<=0)return false;
        if(winRect.Width<720||winRect.Height<520)return true;
        if(winRect.Width>workArea.Width+40||winRect.Height>workArea.Height+40)return true;
        var vis=Rectangle.Intersect(winRect,workArea);
        long area=(long)winRect.Width*winRect.Height;
        long visArea=vis.Width>0&&vis.Height>0?(long)vis.Width*vis.Height:0;
        return area<=0||visArea*100<area*85;
    }
    public static Rectangle ComputeNormalBounds(Rectangle workArea){
        int maxW=Math.Max(640,workArea.Width-20);
        int maxH=Math.Max(500,workArea.Height-20);
        int w=Math.Min(Math.Max(1080,workArea.Width*4/5),maxW);
        int h=Math.Min(Math.Max(740,workArea.Height*4/5),maxH);
        int x=workArea.Left+Math.Max(0,(workArea.Width-w)/2);
        int y=workArea.Top+Math.Max(0,(workArea.Height-h)/2);
        return new Rectangle(x,y,w,h);
    }
    public static bool Test(){
        var screen=new Rectangle(0,0,1920,1040);
        if(NeedsSizeOrMove(new Rectangle(100,80,1200,800),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(100,80,500,400),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(-3000,-3000,1080,760),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(1500,80,1080,760),screen))return false;
        var norm=ComputeNormalBounds(screen);
        return !NeedsSizeOrMove(norm,screen)&&norm.Width>=1080&&norm.Height>=740&&screen.Contains(norm);
    }
}

static class EditorHealPolicy {
    // Dedicated-station fast clear policy:
    // 1) Require >= 2s without remote admin mouse/keyboard input.
    // 2) Attempt 1: Ctrl+A -> BackSpace, then visual recheck.
    // 3) Attempt 2: Ctrl+A -> BackSpace -> Delete (attachments/newlines), then visual recheck.
    // 4) Stubborn composer: switch to safe session and return, then visual recheck once.
    // 5) Still non-empty -> report editor_clear_failed.
    public static string Run(Func<bool> humanIdle2s,Func<int,bool> clearAttempt,Func<bool> visualEmpty,Func<bool> bounceAndReturn){
        if(!humanIdle2s())return "human_active";
        if(clearAttempt(1)&&visualEmpty())return "healed_1";
        if(!humanIdle2s())return "human_active";
        if(clearAttempt(2)&&visualEmpty())return "healed_2";
        if(!humanIdle2s())return "human_active";
        if(bounceAndReturn()&&visualEmpty())return "healed_bounce";
        return "editor_clear_failed";
    }
    public static bool Test(){
        int clears=0,bounces=0;
        if(Run(()=>false,n=>{clears++;return true;},()=>true,()=>{bounces++;return true;})!="human_active")return false;
        if(clears!=0||bounces!=0)return false;
        if(Run(()=>true,n=>{clears++;return true;},()=>clears==1,()=>{bounces++;return true;})!="healed_1")return false;
        clears=0;bounces=0;
        if(Run(()=>true,n=>{clears++;return true;},()=>clears==2,()=>{bounces++;return true;})!="healed_2")return false;
        clears=0;bounces=0;
        if(Run(()=>true,n=>{clears++;return true;},()=>bounces==1,()=>{bounces++;return true;})!="healed_bounce")return false;
        clears=0;bounces=0;
        if(Run(()=>true,n=>{clears++;return true;},()=>false,()=>{bounces++;return true;})!="editor_clear_failed")return false;
        return clears==2&&bounces==1;
    }
}

sealed partial class Observer {
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h,int cmd);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int cx,int cy,uint flags);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint idAttach,uint idAttachTo,bool attach);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Rect rect);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();

    long retryActivation,retryTrayLaunch;
    int restoreFailures,composerRescueTries;

    static Stroke[] ClearAttemptKeys(uint time,bool includeDelete){
        if(!includeDelete){
            return new[]{
                new Stroke(17,false,time),new Stroke(65,false,time),new Stroke(65,true,time),new Stroke(17,true,time),
                new Stroke(8,false,time),new Stroke(8,true,time)
            };
        }
        return new[]{
            new Stroke(17,false,time),new Stroke(65,false,time),new Stroke(65,true,time),new Stroke(17,true,time),
            new Stroke(8,false,time),new Stroke(8,true,time),
            new Stroke(46,false,time),new Stroke(46,true,time)
        };
    }
    static Stroke[] EscapeKeys(uint time){
        return new[]{new Stroke(27,false,time),new Stroke(27,true,time)};
    }
    static bool PhysicalInputPressed(){
        return new[]{1,2,4,16,17,18,91,92}.Any(k=>GetAsyncKeyState(k)<0);
    }
    bool ForegroundIsWeCom(){
        if(bound==null||!WeWindow.Unlocked())return false;
        var fg=GetForegroundWindow();
        if(fg==IntPtr.Zero)return false;
        if(fg==bound.Handle)return true;
        uint pid;
        return GetWindowThreadProcessId(fg,out pid)!=0&&pid==(uint)bound.Pid;
    }
    async Task<bool> SendSyntheticChordAsync(Func<uint,Stroke[]> factory,string kind,bool allowDuringForegroundHold=false){
        Safe();
        if(!WeWindow.Unlocked()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        uint before=Lab.Tick();
        var position=Cursor.Position;
        uint when=unchecked((uint)Environment.TickCount);
        if(when==0||when==before)when=unchecked(before+1);
        var chord=factory(when);
        if(SendInput((uint)chord.Length,chord,Marshal.SizeOf(typeof(Stroke)))!=(uint)chord.Length)return false;
        await Task.Delay(35);
        uint after=Lab.Tick();
        return guard.RecordSyntheticInput(before,when,after,position,Cursor.Position,Now,kind,allowDuringForegroundHold);
    }
    async Task<bool> DismissOverlayWithEsc(bool allowDuringForegroundHold=false){
        if(!ForegroundIsWeCom()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        bool ok=await SendSyntheticChordAsync(EscapeKeys,"esc",allowDuringForegroundHold);
        if(ok){
            Lab.Log("restore24",new{at=Lab.Now,action="dismiss-esc"});
            await Task.Delay(80);
        }
        return ok;
    }
    bool ActivateWindowSafe(IntPtr hwnd){
        if(GetForegroundWindow()==hwnd)return true;
        BringWindowToTop(hwnd);
        if(SetForegroundWindow(hwnd)&&GetForegroundWindow()==hwnd)return true;
        var fg=GetForegroundWindow();
        uint curTid=GetCurrentThreadId();
        uint fgPid,tgtPid;
        uint fgTid=fg!=IntPtr.Zero?GetWindowThreadProcessId(fg,out fgPid):0;
        uint tgtTid=GetWindowThreadProcessId(hwnd,out tgtPid);
        bool attachedFg=false,attachedTgt=false;
        try{
            if(fgTid!=0&&fgTid!=curTid)attachedFg=AttachThreadInput(curTid,fgTid,true);
            if(tgtTid!=0&&tgtTid!=curTid)attachedTgt=AttachThreadInput(curTid,tgtTid,true);
            BringWindowToTop(hwnd);
            SetForegroundWindow(hwnd);
        }finally{
            if(attachedTgt)AttachThreadInput(curTid,tgtTid,false);
            if(attachedFg)AttachThreadInput(curTid,fgTid,false);
        }
        return GetForegroundWindow()==hwnd;
    }
    async Task<bool> RecoverForegroundDedicated(){
        if(!WeWindow.Unlocked()){
            Update("standby","桌面已锁定，解锁后自动复核","locked");
            return false;
        }
        if(PhysicalInputPressed()||!guard.HumanIdle(2000,Now)){
            Update("standby","管理员操作中，稍候自动恢复企微","background");
            return false;
        }
        if(Now<retryActivation)return false;
        retryActivation=Now+2500;
        Safe();
        var all=WeWindow.FindMainWindows(true,true);
        var mains=all.Where(x=>x.Class=="WeWorkWindow").ToList();
        if(mains.Count==0)mains=all;
        if(mains.Count==0){
            if(WeWindow.ProcessRunning()){
                string exe=WeWindow.ExecutablePath();
                if(!String.IsNullOrEmpty(exe)&&Now>=retryTrayLaunch){
                    retryTrayLaunch=Now+8000;
                    try{
                        using(var p=Process.Start(new ProcessStartInfo(exe){UseShellExecute=false})){}
                        Lab.Log("restore24",new{at=Lab.Now,action="tray-wake"});
                        await Task.Delay(700);
                        all=WeWindow.FindMainWindows(true,true);
                        mains=all.Where(x=>x.Class=="WeWorkWindow").ToList();
                        if(mains.Count==0)mains=all;
                    }catch(Exception ex){
                        Lab.Log("restore24",new{at=Lab.Now,action="tray-wake-err",err=ex.GetType().Name});
                    }
                }
            }
            if(mains.Count==0){
                restoreFailures++;
                if(restoreFailures>=2){
                    await ReportFault(1);
                    restoreFailures=0;
                }
                Update("standby",WeWindow.ProcessRunning()?"企微在托盘中，尝试唤醒失败，等待重试":"等待企微登录或打开窗口",
                    WeWindow.ProcessRunning()?"wecom_restore_failed":"missing");
                return false;
            }
        }
        if(mains.Count>1){
            Update("standby","检测到多个企微窗口，暂缓切换","multiple");
            return false;
        }
        var w=mains[0];
        if(w.Dpi!=96){
            Update("standby","请保持企微 100% 缩放","scale");
            return false;
        }
        bool wasHidden=!w.Visible;
        bool wasMini=w.Iconic||IsIconic(w.Handle);
        if(wasHidden){
            ShowWindow(w.Handle,5); // SW_SHOW
            ShowWindow(w.Handle,9); // SW_RESTORE
        }else if(wasMini){
            ShowWindow(w.Handle,9); // SW_RESTORE
        }
        if(wasHidden||wasMini)await Task.Delay(250);
        Rect wr;
        if(GetWindowRect(w.Handle,out wr)){
            var winRect=Rectangle.FromLTRB(wr.x,wr.y,wr.right,wr.bottom);
            var workArea=Screen.FromHandle(w.Handle).WorkingArea;
            if(workArea.Width<=0||workArea.Height<=0)workArea=Screen.PrimaryScreen.WorkingArea;
            if(WindowRestorePlan.NeedsSizeOrMove(winRect,workArea)){
                var norm=WindowRestorePlan.ComputeNormalBounds(workArea);
                SetWindowPos(w.Handle,IntPtr.Zero,norm.Left,norm.Top,norm.Width,norm.Height,0x0004|0x0040);
                await Task.Delay(200);
            }
        }
        bool ok=ActivateWindowSafe(w.Handle);
        await Task.Delay(180);
        if(ok||GetForegroundWindow()==w.Handle){
            var wins=WeWindow.All();
            bound=wins.Count==1&&wins[0].Dpi==96?wins[0]:null;
            if(bound!=null&&Front()){
                await DismissOverlayWithEsc(true);
                guard.ReleaseForegroundHold(Now,2000);
                restoreFailures=0;
                Lab.Log("restore24",new{at=Lab.Now,wasHidden,wasMini,ok=true});
                Update("standby","已自动恢复企微窗口，准备核对","restoring");
                return true;
            }
        }
        restoreFailures++;
        Lab.Log("restore24",new{at=Lab.Now,wasHidden,wasMini,ok=false,restoreFailures});
        if(restoreFailures>=2){
            await ReportFault(1);
            restoreFailures=0;
        }
        Update("standby","企微窗口恢复失败，等待重试","wecom_restore_failed");
        return false;
    }
    bool ClickClientSafe(Point local){
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        var pt=local;
        if(!ClientToScreen(bound.Handle,ref pt))return false;
        var hwnd=WindowFromPoint(pt);
        uint pid;IntPtr result;
        if(hwnd==IntPtr.Zero||GetAncestor(hwnd,2)!=bound.Handle||GetWindowThreadProcessId(hwnd,out pid)==0||
           pid!=(uint)bound.Pid||!ScreenToClient(hwnd,ref pt)||pt.X<0||pt.Y<0)return false;
        var xy=new IntPtr((pt.Y<<16)|(pt.X&65535));
        var down=SendMessageTimeout(hwnd,0x201,new IntPtr(1),xy,0x22,400,out result);
        var up=SendMessageTimeout(hwnd,0x202,IntPtr.Zero,xy,0x22,400,out result);
        return down!=IntPtr.Zero&&up!=IntPtr.Zero;
    }
    async Task RescueComposer(Frame gate){
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return;
        composerRescueTries++;
        Lab.Log("restore24",new{at=Lab.Now,action="rescue-composer",tryNo=composerRescueTries,state=gate.state});
        await DismissOverlayWithEsc(false);
        // Step 1: Click the WeCom left-rail "消息" (Messages) entry (safe left rail, never near close/exit/send).
        if(bound.W>=400&&bound.H>=320){
            ClickClientSafe(new Point(30,118));
            await Task.Delay(350);
            // Step 2: On second rescue attempt, also click the top conversation row so a chat pane opens.
            if(composerRescueTries>=2){
                ClickClientSafe(new Point(150,105));
                await Task.Delay(350);
            }
        }
        if(composerRescueTries>=2){
            using(var check=bound.Paint(3)){
                if(check!=null){
                    var re=await Call('R',0,0,check);
                    if(re.state!="layout"&&re.state!="composer_not_visible"){
                        composerRescueTries=0;
                        return;
                    }
                }
            }
            composerRescueTries=0;
            await ReportFault(2); // composer_not_visible
            Update("standby","未检测到企微输入框，已上报进入快重试","composer_not_visible");
        }
    }
    async Task<bool> BounceToSafeRoomAndBack(Frame gate){
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        try{
            Frame bounce;
            using(var current=bound.Paint(3)){
                if(current==null)return false;
                bounce=await Call('H',gate.group,8,current);
            }
            if(bounce.state!="bounce_click")return false;
            var pane=BoundsOf(gate.chat);
            if(!Hit(new Point(bounce.x,bounce.y),0,pane.Left))return false;
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="bounce_away",dest=bounce.dest});
            await Task.Delay(450);
            // Observe the safe room so active/head/chat/entry re-anchor on an empty composer.
            expected=bounce.dest;
            for(int i=0;i<3;i++){
                var v=await Observe();
                if(v!=null&&active==bounce.dest)break;
                await Task.Delay(250);
            }
            if(active==gate.group)return false;
            await SearchRoom(gate.group,gate.query);
            await Task.Delay(500);
            return Front();
        }catch(OperationCanceledException){throw;}
        catch(Exception ex){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="bounce_err",err=ex.GetType().Name});
            return false;
        }
    }
    async Task<bool> FocusAndClearComposer(Rectangle field,bool includeDelete){
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        var clickPt=new Point(field.Left+Math.Min(42,Math.Max(8,field.Width/2)),
                              field.Top+Math.Min(23,Math.Max(8,field.Height/2)));
        if(!ClickClientSafe(clickPt))return false;
        await Task.Delay(55);
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        bool sent=await SendSyntheticChordAsync(t=>ClearAttemptKeys(t,includeDelete),
            includeDelete?"clear-2":"clear-1",false);
        if(!sent)return false;
        await Task.Delay(120);
        return true;
    }
    async Task<bool> CheckComposerRestored(int group){
        if(!Front())return false;
        using(var fresh=bound.Paint(3)){
            if(fresh==null)return false;
            return (await Call('H',group,2,fresh)).state=="restored";
        }
    }
    async Task<bool> HealEditor(Frame gate,Bitmap original){
        if(!WeWindow.Unlocked()||!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        var field=BoundsOf(gate.entry);
        string tid=gate.ticket!=null&&gate.ticket.Length>=12?gate.ticket.Substring(0,12):"";
        Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="clear_start",id=tid});
        // Attempt 1: Ctrl+A -> BackSpace -> 120ms -> visual check
        if(await FocusAndClearComposer(field,false)&&await CheckComposerRestored(gate.group)){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="healed",attempt=1,id=tid});
            return true;
        }
        // Attempt 2: Ctrl+A -> BackSpace + Delete (clear attachment card / residual newline) -> 120ms -> visual check
        if(await FocusAndClearComposer(field,true)&&await CheckComposerRestored(gate.group)){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="healed",attempt=2,id=tid});
            return true;
        }
        // Attempt 3: Stubborn composer refresh -> switch to safe session (北极星通知中心) and return -> recheck once
        if(await BounceToSafeRoomAndBack(gate)&&await CheckComposerRestored(gate.group)){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="healed_bounce",id=tid});
            return true;
        }
        return false;
    }
    async Task ResolveEditor(Frame gate,Bitmap b,int phase){
        try{if(await HealEditor(gate,b))return;}
        catch(OperationCanceledException){throw;}
        catch(Exception ex){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="clear_err",err=ex.GetType().Name});
        }
        using(var current=bound.Paint(3)){
            if(current!=null)await Call('H',gate.group,phase,current);
        }
    }
}
#endif
