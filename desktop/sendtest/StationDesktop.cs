using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

abstract class StationDesktop : Form {
    protected static readonly string Home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),
                                             @"Polaris-B\AutoIM\Reader15");
    [DllImport("user32.dll")] protected static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] protected static extern bool RegisterHotKey(IntPtr h,int id,uint mods,uint key);
    [DllImport("user32.dll")] protected static extern bool UnregisterHotKey(IntPtr h,int id);
    [DllImport("user32.dll")] protected static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] protected static extern IntPtr GetAncestor(IntPtr h,uint flags);
    [DllImport("user32.dll")] protected static extern uint GetWindowThreadProcessId(IntPtr h,out uint process);
    [DllImport("user32.dll")] protected static extern bool ClientToScreen(IntPtr h,ref Point p);
    [DllImport("user32.dll")] protected static extern bool ScreenToClient(IntPtr h,ref Point p);
    [DllImport("user32.dll")] protected static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] protected static extern IntPtr SendMessageTimeout(
        IntPtr h,uint id,IntPtr w,IntPtr l,uint flags,uint timeout,out IntPtr result);
    [StructLayout(LayoutKind.Sequential)] struct Gui {
        public int size,flags;
        public IntPtr active,focus,capture,menu,move,caret;
        public Rectangle rect;
    }
    [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint thread,ref Gui gui);
    sealed class MonitorState {
        public string state {get;set;}
        public int? polling {get;set;}
    }
    protected readonly JavaScriptSerializer json=new JavaScriptSerializer();
    protected WeWindow bound;
    protected static void Require(bool ok,string msg){if(!ok)throw new InvalidOperationException(msg);}
    protected static bool IsStationB(){
        return Environment.MachineName.Equals("HVV",StringComparison.OrdinalIgnoreCase)
            && Environment.UserName=="94558";
    }
    protected static Rectangle BoundsOf(int[] q){
        Require(q!=null&&q.Length==4,"识别区域缺失。");
        return Rectangle.FromLTRB(q[0],q[1],q[2],q[3]);
    }
    protected static byte[] Pixels(Bitmap bmp,Rectangle box){
        Require(box.Width>0&&box.Height>0&&new Rectangle(Point.Empty,bmp.Size).Contains(box),"窗口区域变化。");
        var data=bmp.LockBits(box,ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
        try{
            int stride=box.Width*4;
            byte[] buf=new byte[stride*box.Height];
            for(int y=0;y<box.Height;y++)
                Marshal.Copy(IntPtr.Add(data.Scan0,y*data.Stride),buf,y*stride,stride);
            return buf;
        }finally{bmp.UnlockBits(data);}
    }
    protected static int[] Edges(Rectangle box){
        return new[]{box.Left,box.Top,box.Right,box.Bottom};
    }
    protected static bool SameEntry(byte[] a,byte[] b,int width){
        int changed;int[] box;
        return SameEntry(a,b,width,out changed,out box);
    }
    protected static bool SameEntry(byte[] a,byte[] b,int width,out int changed,out int[] box){
        changed=0;box=null;
        if(a.Length!=b.Length||width<=0)return false;
        // Ignore a blinking insertion caret only, never an added character or selection.
        int first=width,last=-1,top=-1,bottom=-1;
        for(int i=0;i<a.Length;i+=4){
            if(a[i]==b[i]&&a[i+1]==b[i+1]&&a[i+2]==b[i+2])continue;
            int x=(i/4)%width;
            bottom=(i/4)/width;
            if(top<0)top=bottom;
            first=Math.Min(first,x);last=Math.Max(last,x);changed++;
        }
        if(changed>0)box=new[]{first,top,last+1,bottom+1};
        return last-first<=2&&changed<=72;
    }
    protected void CheckObserver(){
        var info=json.Deserialize<MonitorState>(File.ReadAllText(Path.Combine(Home,"summary.json"),Encoding.UTF8));
        Require(info!=null&&((info.state=="running"&&info.polling==0)||
            new[]{"expired","closed","paused"}.Contains(info.state)),"请先暂停北极星轮询，确认后再试。");
    }
    protected bool HasOpenMenu(out IntPtr menuOwner){
        menuOwner=IntPtr.Zero;
        if(bound==null)return false;
        uint pid;
        var gui=new Gui();gui.size=Marshal.SizeOf(gui);
        uint tid=GetWindowThreadProcessId(bound.Handle,out pid);
        if(tid==0||pid!=(uint)bound.Pid||!GetGUIThreadInfo(tid,ref gui))return false;
        if((gui.flags&0x1C)!=0||gui.menu!=IntPtr.Zero){
            menuOwner=gui.menu!=IntPtr.Zero?gui.menu:bound.Handle;
            return true;
        }
        return false;
    }
    protected bool HasOpenMenu(){
        IntPtr ignored;
        return HasOpenMenu(out ignored);
    }
    // A successful GUI query can legitimately report no Win32 caret on Qt.
    // Never treat a failed query, foreign caret or changed focus as missing.
    protected bool MainCaretIn(Rectangle field,bool allowMissing=false){
        uint pid;
        var gui=new Gui();gui.size=Marshal.SizeOf(gui);
        uint tid=GetWindowThreadProcessId(bound.Handle,out pid);
        if(tid==0||pid!=bound.Pid||!GetGUIThreadInfo(tid,ref gui)||(gui.flags&~1)!=0||
            gui.capture!=IntPtr.Zero||gui.active!=bound.Handle||gui.focus!=bound.Handle)return false;
        if(gui.caret==IntPtr.Zero)return allowMissing;
        return gui.caret==bound.Handle&&field.Contains(gui.rect.Left,gui.rect.Top);
    }
    protected IntPtr FocusedControl(){
        uint pid;
        var gui=new Gui();gui.size=Marshal.SizeOf(gui);
        uint tid=GetWindowThreadProcessId(bound.Handle,out pid);
        Require(tid!=0&&pid==bound.Pid&&GetGUIThreadInfo(tid,ref gui)&&(gui.flags&~1)==0&&gui.capture==IntPtr.Zero&&
            gui.active==bound.Handle&&gui.focus!=IntPtr.Zero&&GetAncestor(gui.focus,2)==bound.Handle&&
            GetWindowThreadProcessId(gui.focus,out pid)==tid&&pid==bound.Pid,"未确认企微输入焦点。");
        return gui.focus;
    }
    protected static Process LaunchModule(string home,string module){
        string source;
        using(var r=new StreamReader(typeof(StationDesktop).Assembly.GetManifestResourceStream(module),Encoding.UTF8)){
            source=r.ReadToEnd();
        }
        // Fixed, compiled-in read-only OCR module. The pipe carries only frames and result codes.
        var info=new ProcessStartInfo(Path.GetFullPath(Path.Combine(home,@"..\runtime\python.exe")),
              "-I -B -X utf8 -c \""+source.Replace("\"","\\\"")+"\""){
            WorkingDirectory=home,CreateNoWindow=true,UseShellExecute=false,
            RedirectStandardInput=true,RedirectStandardOutput=true
        };
        return Process.Start(info);
    }
}
