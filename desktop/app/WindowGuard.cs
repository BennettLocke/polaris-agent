using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Diagnostics;
using System.Linq;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows.Forms;

sealed class WindowGuard {
    internal sealed class Target {
        public string process,cls,role;
        public int x,y,w,h;
        internal Rectangle Bounds {get{return new Rectangle(x,y,w,h);}}
    }
    internal sealed class Window {
        internal IntPtr handle;
        internal uint pid;
        internal string process,cls,title;
        internal Rectangle box;
        internal double scale=1;
        internal string Role {
            get {
                if(process=="WXWork"&&cls=="WeWorkWindow"&&box.Width>=390&&box.Height>=320)return "wecom";
                if(process!="AliWorkbench"||cls!="Qt5152QWindowIcon"||
                   box.Width<800*scale||box.Height<400*scale)return null;
                if(title.Contains("工作台"))return "workbench";
                if(title==""||title.Contains("接待")||title.Contains("客服")||title.Contains("Reception"))return "chat";
                return null;
            }
        }
        internal bool Floating {
            get {
                double w=box.Width/scale,h=box.Height/scale;
                if((process=="ctfmon"&&cls=="CiceroUIWndFrame"||
                    process=="SogouPY"&&cls=="SGToolBar")&&w<=480&&h<=90)return true;
                // Move only narrow tool bars. PopupGuard owns OCR, safety dialogs and hiding.
                return (process=="AliWorkbench"||process=="AliRender")&&cls=="Qt5152QWindowToolSaveBits"&&
                    (title==""||title=="客服接待数据")&&w>=240&&w<=500&&h>=60&&h<=180&&w/h>=2&&w/h<=6;
            }
        }
    }
    static readonly string[] Roles={"workbench","chat","wecom"};
    const string FileName="layout.json";
    Target[] saved;
    readonly JavaScriptSerializer codec=new JavaScriptSerializer{MaxJsonLength=4096};
    internal bool Active {get{return saved!=null;}}
    internal bool paused;
    uint last;
    long since;
    internal void Pause(long now,uint input){paused=true;since=now;last=input;}
    internal bool Waiting(long now,uint input){
        if(paused&&last!=input)Pause(now,input);
        if(paused&&now-since>=300000)paused=false;
        return paused;
    }
    internal static Target[] Capture(List<Window> frame){
        return Roles.Select(role=>{
            var hits=frame.Where(w=>w.Role==role).ToList();
            if(hits.Count!=1)throw new InvalidDataException("请确保千牛工作台、接待窗、企微主窗各有一个可见且未最小化。");
            var win=hits[0];var b=win.box;
            return new Target{role=role,process=win.process,cls=win.cls,x=b.X,y=b.Y,w=b.Width,h=b.Height};
        }).ToArray();
    }
    internal void Save(){
        var snapshot=Capture(Scan());
        new Slots(Host.Root).Write(FileName,codec.Serialize(snapshot));
        saved=snapshot;paused=false;
    }
    internal void Load(){
        string path=Path.Combine(Host.Root,FileName);
        if(!File.Exists(path))return;
        var data=codec.Deserialize<Target[]>(File.ReadAllText(path));
        if(data.Length!=3||!data.Select(t=>t.role).SequenceEqual(Roles)||
            data.Any(t=>t.w<=0||t.h<=0||t.w>32768||t.h>32768))throw new InvalidDataException();
        saved=data;
    }
    internal static Rectangle? Escape(Window win,Rectangle zone,Rectangle area){
        var b=win.box;
        if(!b.IntersectsWith(zone)||!win.Floating)return null;
        foreach(var point in new[]{new Point(zone.Left-b.Width,b.Y),new Point(zone.Right,b.Y),
            new Point(b.X,zone.Top-b.Height),new Point(b.X,zone.Bottom)}){
            var dest=new Rectangle(point,b.Size);
            if(area.Contains(dest))return dest;
        }
        return null;
    }
    internal static void Restore(Target[] layout,List<Window> frame,Func<Rectangle,Rectangle> area,Action<Window,Rectangle> move){
        foreach(var t in layout){
            var hits=frame.Where(w=>w.Role==t.role&&w.process==t.process&&w.cls==t.cls).ToList();
            if(hits.Count!=1)continue;
            var dest=t.Bounds;
            // Wait for the original monitor after a remote display change.
            if(!area(dest).IntersectsWith(dest))continue;
            if(hits[0].box!=dest)move(hits[0],dest);
            if(t.role!="wecom")continue;
            foreach(var w in frame){
                if(!w.Floating)continue;
                var next=Escape(w,dest,area(w.box));
                if(next.HasValue)move(w,next.Value);
            }
        }
    }
    internal void Tick(long now){
        if(!Active)return;
        if(paused&&Waiting(now,Input()))return;
        Restore(saved,Scan(),b=>Screen.FromRectangle(b).Bounds,Move);
    }
    [StructLayout(LayoutKind.Sequential)]struct Rect {public int l,t,r,b;}
    [StructLayout(LayoutKind.Sequential)]struct LastInput {public uint size,time;}
    delegate bool Visitor(IntPtr h,IntPtr arg);
    [DllImport("user32")]static extern bool GetLastInputInfo(ref LastInput input);
    [DllImport("user32")]static extern bool EnumWindows(Visitor visit,IntPtr arg);
    [DllImport("user32")]static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32")]static extern bool IsIconic(IntPtr h);
    [DllImport("user32")]static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32")]static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32")]static extern bool GetWindowRect(IntPtr h,out Rect rect);
    [DllImport("user32",CharSet=CharSet.Unicode)]static extern int GetClassName(IntPtr h,StringBuilder s,int n);
    [DllImport("user32",CharSet=CharSet.Unicode)]static extern int GetWindowText(IntPtr h,StringBuilder s,int n);
    [DllImport("user32")]static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
    internal static uint Input(){
        var input=new LastInput{size=8};
        if(!GetLastInputInfo(ref input))throw new InvalidOperationException();
        return input.time;
    }
    static Window Inspect(IntPtr h){
        uint pid;Rect r;
        if(!IsWindowVisible(h)||IsIconic(h)||GetWindowThreadProcessId(h,out pid)==0)return null;
        var s=new StringBuilder(512);
        if(GetClassName(h,s,512)==0)return null;
        string cls=s.ToString();
        if(cls!="WeWorkWindow"&&cls!="Qt5152QWindowIcon"&&cls!="Qt5152QWindowToolSaveBits"&&
            cls!="CiceroUIWndFrame"&&cls!="SGToolBar")return null;
        if(!GetWindowRect(h,out r)||r.r<=r.l||r.b<=r.t)return null;
        s.Clear();GetWindowText(h,s,512);
        using(var p=Process.GetProcessById((int)pid))
            return new Window{handle=h,pid=pid,process=p.ProcessName,cls=cls,title=s.ToString(),
                scale=Math.Max(1,GetDpiForWindow(h)/96.0),box=Rectangle.FromLTRB(r.l,r.t,r.r,r.b)};
    }
    static List<Window> Scan(){
        var result=new List<Window>();
        EnumWindows(delegate(IntPtr h,IntPtr unused){
            try{var w=Inspect(h);if(w!=null)result.Add(w);}
            catch(ArgumentException){}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
            return true;
        },IntPtr.Zero);
        return result;
    }
    static void Move(Window w,Rectangle b){
        var fresh=Inspect(w.handle);
        if(fresh==null||fresh.pid!=w.pid||fresh.process!=w.process||fresh.cls!=w.cls||
            fresh.title!=w.title||fresh.box!=w.box)return;
        // Async, preserve activation, visibility and Z order.
        SetWindowPos(w.handle,IntPtr.Zero,b.X,b.Y,b.Width,b.Height,0x4000|0x10|4);
    }
}
