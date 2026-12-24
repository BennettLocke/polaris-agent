using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Text;
using System.Linq;

sealed class WeWindow {
 [StructLayout(LayoutKind.Sequential)]struct Rect {public int X,Y,R,B;}
 delegate bool Callback(IntPtr h,IntPtr l);
 [DllImport("user32.dll")]static extern bool EnumWindows(Callback fn,IntPtr arg);
 [DllImport("user32.dll")]static extern bool GetClientRect(IntPtr h,out Rect r);
 [DllImport("user32.dll")]static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]static extern bool IsIconic(IntPtr h);
 [DllImport("user32.dll")]static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern int GetClassName(IntPtr h,StringBuilder name,int count);
 [DllImport("user32.dll")]static extern uint GetDpiForWindow(IntPtr h);
 [DllImport("user32.dll")]static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
 [DllImport("user32.dll")]static extern IntPtr OpenInputDesktop(uint flags,bool inherit,uint access);
 [DllImport("user32.dll")]static extern bool CloseDesktop(IntPtr desktop);
 public IntPtr Handle;
 public int W,H,Pid,Dpi;
 public bool Visible,Iconic;
 public string Class,Version;
 public static bool Unlocked(){
    var desktop=OpenInputDesktop(0,false,1);
    if(desktop==IntPtr.Zero)return false;
    CloseDesktop(desktop);return true;
 }
 public static bool ProcessRunning(){
    int sid=Process.GetCurrentProcess().SessionId;
    var procs=Process.GetProcessesByName("WXWork");
    try{return procs.Any(p=>p.SessionId==sid);}
    finally{foreach(var p in procs)p.Dispose();}
 }
 public static string ExecutablePath(){
    int sid=Process.GetCurrentProcess().SessionId;
    var procs=Process.GetProcessesByName("WXWork");
    try{
        foreach(var p in procs){
            if(p.SessionId!=sid)continue;
            try{
                string exe=p.MainModule.FileName;
                if(!String.IsNullOrEmpty(exe)&&System.IO.File.Exists(exe))return exe;
            }catch{}
        }
        return "";
    }finally{foreach(var p in procs)p.Dispose();}
 }
 public static List<WeWindow> All(){return All(false);}
 public static List<WeWindow> All(bool includeMinimized){
    return FindMainWindows(includeMinimized,false);
 }
 public static List<WeWindow> FindMainWindows(bool includeMinimized,bool includeHidden){
    var found=new List<WeWindow>();
    int sid=Process.GetCurrentProcess().SessionId;
    var procs=Process.GetProcessesByName("WXWork");
    var ids=new HashSet<int>();
    try{
        foreach(var p in procs)if(p.SessionId==sid)ids.Add(p.Id);
    }finally{foreach(var p in procs)p.Dispose();}
    if(ids.Count==0)return found;
    EnumWindows(delegate(IntPtr h,IntPtr ignore){
        uint id;Rect r;
        if(GetWindowThreadProcessId(h,out id)==0||!ids.Contains((int)id))return true;
        bool vis=IsWindowVisible(h);
        bool mini=IsIconic(h);
        if(!vis&&!includeHidden)return true;
        if(mini&&!includeMinimized)return true;
        var name=new StringBuilder(96);GetClassName(h,name,96);
        string cls=name.ToString();
        if(!Guard.ContentWindow(cls))return true;
        bool isMain=cls=="WeWorkWindow";
        // Hidden or iconic windows only qualify if they are the actual main WeWorkWindow.
        if((!vis||mini)&&!isMain)return true;
        bool gotClient=GetClientRect(h,out r);
        if(!mini&&vis){
            // Always require normal client bounds for visible windows so 0x0/tiny ghost WeWorkWindow
            // helpers are never counted as duplicate main windows.
            if(!gotClient||r.R<390||r.B<320||r.R>6000||r.B>4000)return true;
        }
        string v="";
        try{using(var p=Process.GetProcessById((int)id))v=p.MainModule.FileVersionInfo.FileVersion;}catch{}
        int dpi=(int)GetDpiForWindow(h);
        found.Add(new WeWindow{
            Handle=h,Pid=(int)id,W=gotClient?r.R:0,H=gotClient?r.B:0,
            Visible=vis,Iconic=mini,
            Class=cls,Version=v,Dpi=dpi>0?dpi:96
        });
        return true;
    },IntPtr.Zero);
    return found.OrderByDescending(a=>a.Class=="WeWorkWindow"?1:0)
        .ThenByDescending(a=>a.Visible?1:0)
        .ThenByDescending(a=>a.W*a.H).ToList();
 }
 public bool Same(){
    uint id;Rect r;
    return IsWindowVisible(Handle)&&!IsIconic(Handle)&&GetWindowThreadProcessId(Handle,out id)!=0&&id==(uint)Pid
      &&GetClientRect(Handle,out r)&&r.R==W&&r.B==H&&(int)GetDpiForWindow(Handle)==Dpi&&Unlocked();
 }
 public Bitmap Paint(int mode){
    // Render only the selected WXWork client to memory, without desktop capture.
    var b=new Bitmap(W,H,PixelFormat.Format32bppRgb);
    bool ok;
    using(var g=Graphics.FromImage(b)){
        IntPtr dc=g.GetHdc();
        try{ok=PrintWindow(Handle,dc,mode==1?1u:3u);}
        finally{g.ReleaseHdc(dc);}
    }
    if(ok)return b;
    b.Dispose();return null;
 }
}
