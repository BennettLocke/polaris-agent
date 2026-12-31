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
    public static bool IsValidVisibleSize(int w,int h){
        return w>=390&&h>=320&&w<=6000&&h<=4000;
    }
    // Strict 3-tier main window selection:
    // Tier 1: normal visible windows (390<=W<=6000 && 320<=H<=4000). Report "multiple" ONLY if >1 visible main window.
    // Tier 2: if 0 visible, check minimized (Iconic) WeWorkWindow. Report "multiple" only if >1 iconic main window.
    // Tier 3: if 0 visible & 0 iconic, check hidden WeWorkWindow (tray). Never report "multiple" on hidden helpers;
    //         pick the single best candidate (largest area).
    public static int SelectMainIndex(bool[] visible,bool[] iconic,bool[] isWeWork,int[] widths,int[] heights,out string outcome){
        int n=visible.Length;
        int visCount=0,visIdx=-1;
        for(int i=0;i<n;i++){
            if(visible[i]&&!iconic[i]&&IsValidVisibleSize(widths[i],heights[i])){
                visCount++;
                visIdx=i;
            }
        }
        if(visCount>1){outcome="multiple";return -1;}
        if(visCount==1){outcome="visible";return visIdx;}

        int miniCount=0,miniIdx=-1;
        for(int i=0;i<n;i++){
            if(visible[i]&&iconic[i]&&isWeWork[i]){
                miniCount++;
                miniIdx=i;
            }
        }
        if(miniCount>1){outcome="multiple";return -1;}
        if(miniCount==1){outcome="minimized";return miniIdx;}

        int bestIdx=-1;
        long bestArea=-1;
        for(int i=0;i<n;i++){
            if(!visible[i]&&isWeWork[i]){
                long area=(long)Math.Max(0,widths[i])*Math.Max(0,heights[i]);
                if(bestIdx<0||area>bestArea){bestIdx=i;bestArea=area;}
            }
        }
        if(bestIdx>=0){outcome="hidden";return bestIdx;}
        outcome="missing";
        return -1;
    }
    public static bool NeedsSizeOrMove(Rectangle winRect,Rectangle workArea){
        if(workArea.Width<=0||workArea.Height<=0)return false;
        if(winRect.Width<620||winRect.Height<480)return true;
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
    public static long NextRestoreDelayMs(int consecutiveFlapsOrFailures){
        if(consecutiveFlapsOrFailures<=0)return 2500;
        long[] ladder={3000,6000,12000,30000};
        return ladder[Math.Min(consecutiveFlapsOrFailures-1,ladder.Length-1)];
    }
    // Never send VK_ESCAPE to WeWorkWindow (WeCom 5.0 hides the main window to system tray on ESC).
    // Only emit Win32 WM_CANCELMODE (0x001F) when an actual menu/popup mode is detected.
    public static string MenuDismissAction(bool hasOpenMenu){
        return hasOpenMenu?"WM_CANCELMODE":"none";
    }
    public static bool Test(){
        var screen=new Rectangle(0,0,1920,1040);
        if(NeedsSizeOrMove(new Rectangle(100,80,1200,800),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(100,80,500,400),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(-3000,-3000,1080,760),screen))return false;
        if(!NeedsSizeOrMove(new Rectangle(1500,80,1080,760),screen))return false;
        var norm=ComputeNormalBounds(screen);
        if(NeedsSizeOrMove(norm,screen)||norm.Width<1080||norm.Height<740||!screen.Contains(norm))return false;
        string outcome;
        // 1 normal visible main window + hidden & 0x0/tiny WeWorkWindow helpers -> selects visible main, never multiple.
        int idx=SelectMainIndex(
            new[]{false,true,true,false,true},
            new[]{false,false,false,false,false},
            new[]{true,true,true,true,true},
            new[]{0,1280,0,800,120},
            new[]{0,860,0,600,40},
            out outcome);
        if(idx!=1||outcome!="visible")return false;
        // 2 real visible main windows -> multiple.
        idx=SelectMainIndex(
            new[]{true,true,false},
            new[]{false,false,false},
            new[]{true,true,true},
            new[]{1200,1100,0},
            new[]{800,760,0},
            out outcome);
        if(idx!=-1||outcome!="multiple")return false;
        // 0 visible + 1 minimized + multiple hidden helpers -> minimized.
        idx=SelectMainIndex(
            new[]{false,true,false},
            new[]{false,true,false},
            new[]{true,true,true},
            new[]{0,0,900},
            new[]{0,0,600},
            out outcome);
        if(idx!=1||outcome!="minimized")return false;
        // 0 visible + 0 minimized + multiple hidden tray WeWorkWindow -> picks largest hidden handle, never multiple.
        idx=SelectMainIndex(
            new[]{false,false,false},
            new[]{false,false,false},
            new[]{true,true,true},
            new[]{0,1100,200},
            new[]{0,740,100},
            out outcome);
        if(idx!=1||outcome!="hidden")return false;
        // Anti-flap backoff and safe WM_CANCELMODE-only menu dismissal (never VK_ESCAPE).
        if(MenuDismissAction(false)!="none"||MenuDismissAction(true)!="WM_CANCELMODE")return false;
        if(NextRestoreDelayMs(0)!=2500||NextRestoreDelayMs(1)!=3000||NextRestoreDelayMs(2)!=6000||
           NextRestoreDelayMs(3)!=12000||NextRestoreDelayMs(4)!=30000||NextRestoreDelayMs(10)!=30000)return false;
        return true;
    }
}

sealed class ComposerBreaker {
    public const int Limit=3;
    public const long CooldownMs=60000;
    public int attempts,room;
    public long retryAt;
    public bool Open {get{return attempts>=Limit;}}
    public bool Reserve(long now){
        if(Open||now<retryAt)return false;
        attempts++;
        retryAt=now+CooldownMs;
        return true;
    }
    public bool Observe(int mask,string state,bool manual=false,int group=0){
        if(attempts==0)return false;
        if(!manual&&((room!=0&&group!=room)||mask!=15||state=="layout"||state=="composer_not_visible"))return false;
        attempts=room=0;retryAt=0;
        return true;
    }
    public static bool Test(){
        for(int success=1;success<=Limit;success++){
            var b=new ComposerBreaker();
            for(int i=0;i<success;i++){
                long now=i*CooldownMs;
                if(!b.Reserve(now)||b.Reserve(now+CooldownMs-1)||b.attempts!=i+1)return false;
            }
            if(!b.Observe(15,"pending")||b.attempts!=0||!b.Reserve(success*CooldownMs-1))return false;
        }
        var global=new ComposerBreaker();
        for(int i=0;i<3;i++)if(!global.Reserve(i*CooldownMs))return false;
        if(!global.Open||global.Observe(3,"layout")||global.Reserve(10*CooldownMs))return false;
        if(!global.Observe(15,"restored")||global.Open||global.attempts!=0)return false;
        var stuck=new ComposerBreaker{room=2};
        for(int i=0;i<1509;i++){
            if(stuck.Reserve(i*CooldownMs)!=(i<Limit)||stuck.Observe(3,"composer_not_visible",false,2)||stuck.Observe(15,"pending",false,1))return false;
        }
        if(!stuck.Open||stuck.attempts!=3||stuck.Observe(15,"composer_not_visible"))return false;
        if(!stuck.Observe(15,"pending",false,2)||stuck.Open||!stuck.Reserve(0))return false;
        return stuck.Observe(3,"layout",true)&&stuck.attempts==0;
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
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int cx,int cy,uint flags);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint idAttach,uint idAttachTo,bool attach);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Rect rect);
    [DllImport("user32.dll")] static extern IntPtr FindWindowEx(IntPtr parent,IntPtr childAfter,string cls,string title);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();

    long retryActivation,retryTrayLaunch,lastRestoreOkAt;
    int restoreFailures,restoreFlaps;
    const string BreakerFile="composer-breaker.json";
    readonly ComposerBreaker breaker=Lab.Get<ComposerBreaker>(Path.Combine(Lab.Run,BreakerFile))??new ComposerBreaker();
    int layoutMask=-1;
    long retryBounds;
    bool checkingRescue;
    int missingSamples,missingRoom;
    async Task<bool> ObserveBreaker(){
        if(!breaker.Open)return false;
        checkingRescue=false;
        using(var frame=bound.Paint(3)){
            if(frame!=null){
                var probe=await Call('H',0,11,frame);
                layoutMask=probe.layoutMask;
                // Pre-upgrade room-scoped counters must not freeze the whole station.
                if(breaker.room!=0)breaker.room=0;
                ResetComposer(probe);
                if(!breaker.Open)return false;
            }
        }
        Update("standby","布局复位已暂停，只读观察中，恢复后自动解除","layout");
        await Task.Delay(10000);
        return true;
    }

    void ResetComposer(Frame gate){
        string reset=Path.Combine(Lab.Control,"reset-composer");
        bool manual=File.Exists(reset);
        if(manual)File.Delete(reset);
        if(breaker.Observe(gate.layoutMask,gate.state,manual,gate.group)){
            checkingRescue=false;
            Lab.Put(BreakerFile,breaker);
            Lab.Log("restore24",new{at=Lab.Now,action="composer-reset",manual});
        }
    }
    bool CorrectForegroundBounds(){
        Rect r;
        if(!GetWindowRect(bound.Handle,out r))return false;
        var area=Screen.FromHandle(bound.Handle).WorkingArea;
        if(!WindowRestorePlan.NeedsSizeOrMove(Rectangle.FromLTRB(r.x,r.y,r.right,r.bottom),area))return false;
        layoutMask=-1;
        Update("standby","企微外框偏移或尺寸异常，等待自动复位或一键平铺","window_bounds");
        if(!breaker.Open&&Now>=retryBounds&&Quiet()&&Front()&&!PhysicalInputPressed()){
            var b=WindowRestorePlan.ComputeNormalBounds(area);
            retryBounds=Now+30000;
            SetWindowPos(bound.Handle,IntPtr.Zero,b.Left,b.Top,b.Width,b.Height,0x0004|0x0040);
        }
        return true;
    }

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
    static Stroke[] MissingUps(Stroke[] keys,uint count){
        var down=new System.Collections.Generic.List<ushort>();
        foreach(var k in keys.Take((int)count)){
            if(k.key.flags==2)down.Remove(k.key.vk);
            else down.Add(k.key.vk);
        }
        down.Reverse();
        return down.Select(v=>new Stroke(v,true,keys[0].key.time)).ToArray();
    }
    static void ReleasePartial(Stroke[] keys,uint count){
        if(count==0||count>=keys.Length)return;
        var ups=MissingUps(keys,count);
        foreach(var up in ups)SendInput(1,new[]{up},Marshal.SizeOf(typeof(Stroke)));
    }
    async Task<bool> SendSyntheticChordAsync(Func<uint,Stroke[]> factory,string kind,bool allowDuringForegroundHold=false){
        Safe();
        if(!WeWindow.Unlocked()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        uint before=Lab.Tick();
        var position=Cursor.Position;
        uint when=unchecked((uint)Environment.TickCount);
        if(when==0||when==before)when=unchecked(before+1);
        var chord=factory(when);
        uint written=SendInput((uint)chord.Length,chord,Marshal.SizeOf(typeof(Stroke)));
        ReleasePartial(chord,written);
        if(written!=chord.Length)return false;
        await Task.Delay(35);
        uint after=Lab.Tick();
        return guard.RecordSyntheticInput(before,when,after,position,Cursor.Position,Now,kind,allowDuringForegroundHold);
    }
    IntPtr FindWeComPopupMenu(){
        if(bound==null)return IntPtr.Zero;
        IntPtr cur=IntPtr.Zero;
        while((cur=FindWindowEx(IntPtr.Zero,cur,"#32768",null))!=IntPtr.Zero){
            uint pid;
            if(IsWindowVisible(cur)&&GetWindowThreadProcessId(cur,out pid)!=0&&pid==(uint)bound.Pid)
                return cur;
        }
        return IntPtr.Zero;
    }
    // Cancel an open Win32 popup/context menu safely via WM_CANCELMODE (0x001F).
    // NEVER send VK_ESCAPE to WeWorkWindow — WeCom 5.0 treats ESC on the main window as "hide to tray".
    bool DismissOpenMenuSafe(){
        if(bound==null||!WeWindow.Unlocked()||!ForegroundIsWeCom())return false;
        IntPtr menuOwner;
        bool open=HasOpenMenu(out menuOwner);
        IntPtr popupMenu=FindWeComPopupMenu();
        if(WindowRestorePlan.MenuDismissAction(open||popupMenu!=IntPtr.Zero)!="WM_CANCELMODE")return false;
        IntPtr ignored;
        if(popupMenu!=IntPtr.Zero){
            SendMessageTimeout(popupMenu,0x001F,IntPtr.Zero,IntPtr.Zero,0x22,250,out ignored);
        }
        if(menuOwner!=IntPtr.Zero&&menuOwner!=popupMenu){
            SendMessageTimeout(menuOwner,0x001F,IntPtr.Zero,IntPtr.Zero,0x22,250,out ignored);
        }
        if(bound.Handle!=menuOwner&&bound.Handle!=popupMenu){
            SendMessageTimeout(bound.Handle,0x001F,IntPtr.Zero,IntPtr.Zero,0x22,250,out ignored);
        }
        Lab.Log("restore24",new{at=Lab.Now,action="cancel-mode",hasPopup=popupMenu!=IntPtr.Zero,hasGuiMenu=open});
        return true;
    }
    void NoteForegroundStable(){
        restoreFailures=0;
        restoreFlaps=0;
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
    async Task<bool> TryWakeTrayProcessAsync(){
        if(!WeWindow.ProcessRunning()||Now<retryTrayLaunch)return false;
        string exe=WeWindow.ExecutablePath();
        if(String.IsNullOrEmpty(exe))return false;
        retryTrayLaunch=Now+8000;
        try{
            using(var p=Process.Start(new ProcessStartInfo(exe){UseShellExecute=false})){}
            Lab.Log("restore24",new{at=Lab.Now,action="tray-wake"});
            await Task.Delay(700);
            return true;
        }catch(Exception ex){
            Lab.Log("restore24",new{at=Lab.Now,action="tray-wake-err",err=ex.GetType().Name});
            return false;
        }
    }
    WeWindow PickWeComWindowTiered(out string outcome){
        // Tier 1: normal visible main windows (390<=W<=6000 && 320<=H<=4000).
        var visible=WeWindow.All(false);
        if(visible.Count>1){outcome="multiple";return null;}
        if(visible.Count==1){outcome="visible";return visible[0];}

        // Tier 2: minimized (Iconic) main windows (only when 0 visible).
        var iconic=WeWindow.FindMainWindows(true,false).Where(x=>x.Iconic).ToList();
        if(iconic.Count>1){outcome="multiple";return null;}
        if(iconic.Count==1){outcome="minimized";return iconic[0];}

        // Tier 3: hidden WeWorkWindow (tray) only when 0 visible & 0 iconic.
        // Never report "multiple" on hidden helper handles; pick the single best candidate.
        var hidden=WeWindow.FindMainWindows(true,true).Where(x=>!x.Visible&&x.Class=="WeWorkWindow").ToList();
        if(hidden.Count>0){outcome="hidden";return hidden[0];}
        outcome="missing";
        return null;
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
        if(lastRestoreOkAt>0&&Now-lastRestoreOkAt<10000){
            restoreFlaps++;
        }else if(lastRestoreOkAt>0&&Now-lastRestoreOkAt>=10000){
            restoreFlaps=0;
        }
        retryActivation=Now+WindowRestorePlan.NextRestoreDelayMs(Math.Max(restoreFailures,restoreFlaps));
        Safe();
        string tier;
        var w=PickWeComWindowTiered(out tier);
        if(tier=="multiple"){
            Update("standby","检测到多个企微窗口，暂缓切换","multiple");
            return false;
        }
        if(w==null&&WeWindow.ProcessRunning()){
            if(await TryWakeTrayProcessAsync()){
                w=PickWeComWindowTiered(out tier);
                if(tier=="multiple"){
                    Update("standby","检测到多个企微窗口，暂缓切换","multiple");
                    return false;
                }
            }
        }
        if(w==null){
            restoreFailures++;
            retryActivation=Now+WindowRestorePlan.NextRestoreDelayMs(restoreFailures);
            if(restoreFailures>=2){
                await ReportFault(1);
                restoreFailures=0;
            }
            Update("standby",WeWindow.ProcessRunning()?"企微在托盘中，尝试唤醒失败，等待重试":"等待企微登录或打开窗口",
                WeWindow.ProcessRunning()?"wecom_restore_failed":"missing");
            return false;
        }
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
        // If showing a hidden candidate didn't surface a real visible main window, fall back to WXWork.exe tray wake.
        if(wasHidden&&WeWindow.All(false).Count==0&&await TryWakeTrayProcessAsync()){
            var woken=WeWindow.All(false);
            if(woken.Count==1){w=woken[0];}
        }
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
        if((ok||GetForegroundWindow()==w.Handle)&&IsWindowVisible(w.Handle)&&!IsIconic(w.Handle)){
            var wins=WeWindow.All();
            bound=wins.Count==1&&wins[0].Dpi==96?wins[0]:null;
            if(bound!=null&&IsWindowVisible(bound.Handle)&&!IsIconic(bound.Handle)&&Front()){
                if(DismissOpenMenuSafe())await Task.Delay(60);
                if(IsWindowVisible(bound.Handle)&&!IsIconic(bound.Handle)&&Front()){
                    guard.ReleaseForegroundHold(Now,2000);
                    restoreFailures=0;
                    lastRestoreOkAt=Now;
                    Lab.Log("restore24",new{at=Lab.Now,tier,wasHidden,wasMini,ok=true});
                    Update("standby","已自动恢复企微窗口，准备核对","restoring");
                    return true;
                }
            }
        }
        restoreFailures++;
        retryActivation=Now+WindowRestorePlan.NextRestoreDelayMs(Math.Max(restoreFailures,restoreFlaps));
        Lab.Log("restore24",new{at=Lab.Now,tier,wasHidden,wasMini,ok=false,restoreFailures,restoreFlaps});
        if(restoreFailures>=2){
            await ReportFault(1);
            restoreFailures=0;
        }
        Update("standby","企微窗口恢复失败，等待重试","wecom_restore_failed");
        return false;
    }
    bool ClickClientSafe(Point local,bool mainOnly=false){
        if(!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now))return false;
        var pt=local;
        if(!ClientToScreen(bound.Handle,ref pt))return false;
        var hwnd=WindowFromPoint(pt);
        uint pid;IntPtr result;
        if(mainOnly&&(hwnd!=bound.Handle||ControlClass(hwnd)!="WeWorkWindow"))return false;
        if(hwnd==IntPtr.Zero||GetAncestor(hwnd,2)!=bound.Handle||GetWindowThreadProcessId(hwnd,out pid)==0||
           pid!=(uint)bound.Pid||!ScreenToClient(hwnd,ref pt)||pt.X<0||pt.Y<0)return false;
        var xy=new IntPtr((pt.Y<<16)|(pt.X&65535));
        var down=SendMessageTimeout(hwnd,0x201,new IntPtr(1),xy,0x22,400,out result);
        var up=SendMessageTimeout(hwnd,0x202,IntPtr.Zero,xy,0x22,400,out result);
        return down!=IntPtr.Zero&&up!=IntPtr.Zero;
    }
    void RescueComposer(Frame gate){
        // Persist the budget before touching the window, even across executor restarts.
        if(!Quiet()||!Front()||PhysicalInputPressed()||!guard.HumanIdle(2000,Now)||
           !breaker.Reserve(DateTime.UtcNow.Ticks/TimeSpan.TicksPerMillisecond))return;
        breaker.room=gate.dest;
        Lab.Put(BreakerFile,breaker);
        checkingRescue=true;
        expected=0;
        Lab.Log("restore24",new{at=Lab.Now,action="rescue-composer",tryNo=breaker.attempts,state=gate.state,layoutMask});
        if(DismissOpenMenuSafe())return;
        // No guessed clicks without geometry. Refresh the existing window in place.
        ShowWindow(bound.Handle,9);
        bound=null;
    }
    bool bouncingEditor;
    async Task<bool> BounceToSafeRoomAndBack(Frame gate){
        if(bouncingEditor||!EditorIdle())return false;
        try{
            bouncingEditor=true;
            Frame bounce;
            using(var current=bound.Paint(3)){
                if(current==null)return false;
                bounce=await Call('H',gate.group,8,current);
                if(bounce.state!="bounce_click"||!EditorIdle())return false;
                var zone=BoundsOf(bounce.guard);
                if(!zone.Contains(bounce.x,bounce.y)||zone.Right>=BoundsOf(gate.chat).Left)return false;
                using(var fresh=bound.Paint(3)){
                    if(fresh==null||!Pixels(current,zone).SequenceEqual(Pixels(fresh,zone)))return false;
                }
            }
            var pane=BoundsOf(gate.chat);
            if(!Hit(new Point(bounce.x,bounce.y),0,pane.Left))return false;
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="bounce_away",dest=bounce.dest});
            await Task.Delay(450);
            for(int i=0;i<3;i++){
                if(!EditorIdle())return false;
                using(var frame=bound.Paint(3)){
                    if(frame==null)return false;
                    var back=await Call('H',gate.group,12,frame);
                    if(back.state=="revoked")return false;
                    if(back.state=="bounce_return"&&back.dest==gate.group){
                        var zone=BoundsOf(back.guard);
                        var point=new Point(back.x,back.y);
                        int left=BoundsOf(back.chat).Left;
                        if(!zone.Contains(point)||zone.Right>=left||!EditorIdle())return false;
                        using(var fresh=bound.Paint(3)){
                            if(fresh==null||!Pixels(frame,zone).SequenceEqual(Pixels(fresh,zone)))return false;
                        }
                        if(!Hit(point,0,left))return false;
                        await Task.Delay(500);
                        return Front();
                    }
                }
                await Task.Delay(250);
            }
            return false;
        }catch(OperationCanceledException){throw;}
        catch(Exception ex){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="bounce_err",err=ex.GetType().Name});
            return false;
        }finally{bouncingEditor=false;}
    }
    bool EditorIdle(){
        Quiet(); // Refresh the physical input tick after OCR and asynchronous waits.
        return Front()&&!PhysicalInputPressed()&&guard.HumanIdle(2000,Now);
    }
    bool ComposerFocus(IntPtr focus,Rectangle field,bool destructive=false){
        if(!Front()||focus==IntPtr.Zero||focus!=FocusedControl())return false;
        var point=new Point(field.Left+42,field.Top+23);
        if(!ClientToScreen(bound.Handle,ref point)||WindowFromPoint(point)!=focus)return false;
        // Both destructive callers have clicked this field and rechecked
        // its room and geometry with H. Qt need not publish a Win32 caret.
        if(focus==bound.Handle)return ControlClass(focus)=="WeWorkWindow"&&
            (!destructive||(EditorIdle()&&MainCaretIn(field,true)));
        return NativeEdit(ControlClass(focus));
    }
    async Task<bool> FocusAndClearComposer(Frame gate,bool includeDelete){
        // Recheck the actual room and field before each destructive attempt.
        Rectangle field;
        using(var fresh=bound.Paint(3)){
            if(fresh==null)return false;
            var proof=await Call('H',gate.group,0,fresh);
            if(proof.state!="editor"||proof.group!=gate.group)return false;
            field=BoundsOf(proof.entry);
        }
        if(!EditorIdle())return false;
        var clickPt=new Point(field.Left+Math.Min(42,Math.Max(8,field.Width/2)),
                              field.Top+Math.Min(23,Math.Max(8,field.Height/2)));
        if(!ClickClientSafe(clickPt))return false;
        await Task.Delay(55);
        var focus=FocusedControl();
        if(!EditorIdle()||!ComposerFocus(focus,field))return false;
        using(var fresh=bound.Paint(3)){
            if(fresh==null)return false;
            var proof=await Call('H',gate.group,0,fresh);
            if(proof.state!="editor"||proof.group!=gate.group||BoundsOf(proof.entry)!=field||
               !EditorIdle()||!ComposerFocus(focus,field,true))return false;
        }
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
        string tid=gate.ticket!=null&&gate.ticket.Length>=12?gate.ticket.Substring(0,12):"";
        Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="clear_start",id=tid});
        // Attempt 1: Ctrl+A -> BackSpace -> 120ms -> visual check
        if(await FocusAndClearComposer(gate,false)&&await CheckComposerRestored(gate.group)){
            Lab.Log("editor_heal",new{at=Lab.Now,g=gate.group,action="healed",attempt=1,id=tid});
            return true;
        }
        // Attempt 2: Ctrl+A -> BackSpace + Delete (clear attachment card / residual newline) -> 120ms -> visual check
        if(await FocusAndClearComposer(gate,true)&&await CheckComposerRestored(gate.group)){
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
        // Yielding to physical input is not a failed recovery.
        if(!EditorIdle())return;
        using(var current=bound.Paint(3)){
            if(current!=null)await Call('H',gate.group,phase,current);
        }
    }
}
#endif
