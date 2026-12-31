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
        public bool tiled;
        internal Rectangle Bounds {get{return new Rectangle(x,y,w,h);}}
    }
    internal sealed class Window {
        internal IntPtr handle;
        internal uint pid;
        internal string process,cls,title;
        internal Rectangle box;
        internal double scale=1;
        internal bool iconic;
        internal string Role {
            get {return Identify(false);}
        }
        internal string Identify(bool tile){
            if(process=="WXWork"&&cls=="WeWorkWindow"&&box.Width>=390&&box.Height>=320)return "wecom";
            if(process!="AliWorkbench"||cls!="Qt5152QWindowIcon"||
               (tile ? box.Width<390||box.Height<200 : box.Width<800*scale||box.Height<400*scale))return null;
            if(title.Contains("工作台"))return "workbench";
            if(title==""||title.Contains("接待")||title.Contains("客服")||title.Contains("Reception"))return "chat";
            return null;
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
    string notice;
    internal string Status {get{return notice??(Active?"已锁定 "+saved.Length+" 个窗口":"尚未锁定布局");}}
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
        Store(Capture(Scan()));
        notice=null;
    }
    void Store(Target[] snapshot){
        new Slots(Host.Root).Write(FileName,codec.Serialize(snapshot));
        saved=snapshot;paused=false;
    }
    internal void Load(){
        string path=Path.Combine(Host.Root,FileName);
        if(!File.Exists(path))return;
        var data=codec.Deserialize<Target[]>(File.ReadAllText(path));
        if(data==null||data.Length==0||data.Length>3||data.Any(t=>t==null)||
            !data.Select(t=>t.role).SequenceEqual(Roles.Where(r=>data.Any(t=>t.role==r)))||
            data.Any(t=>t.tiled!=data[0].tiled)||(!data[0].tiled&&data.Length!=3)||
            data.Any(t=>t.w<=0||t.h<=0||t.w>32768||t.h>32768))throw new InvalidDataException();
        saved=data;
    }
    internal static Rectangle[] Cells(Rectangle area){
        int half=area.Width/2, top=(int)Math.Round(area.Height*0.48);
        return new[]{
            new Rectangle(area.Left,area.Top,half,top),
            new Rectangle(area.Left,area.Top+top,half,area.Height-top),
            new Rectangle(area.Left+half,area.Top,area.Width-half,area.Height)
        };
    }
    // Anchor oversized left windows to the divider, even if their left edge must go off-screen.
    internal static Rectangle Fit(int index,Rectangle cell,Size actual){
        return new Rectangle(cell.Right-actual.Width,index==0?cell.Bottom-actual.Height:cell.Top,
            actual.Width,actual.Height);
    }
    static readonly string[] Names={"千牛工作台","千牛接待窗","企微主窗"};
    internal static Target[] Arrange(List<Window> frame,Rectangle area,Func<Window,Rectangle,Rectangle?> place,List<string> notes){
        var cells=Cells(area);
        var result=new Target[3];
        // Measure WeCom first in case it requires more than half of the screen.
        foreach(int i in new[]{2,0,1}){
            var hits=frame.Where(w=>w.Identify(true)==Roles[i]).ToList();
            if(hits.Count!=1){
                notes.Add(Names[i]+(hits.Count==0?"未打开":"有多个，已跳过"));
                continue;
            }
            var win=hits[0];
            var cell=cells[i];
            if(cell.Width<=0){notes.Add(Names[i]+"没有可用空间");continue;}
            var bounds=place(win,cell);
            if(bounds.HasValue){
                var fit=Fit(i,cell,bounds.Value.Size);
                if(bounds.Value!=fit)bounds=place(win,fit);
            }
            if(!bounds.HasValue||bounds.Value.Width<cell.Width||
                bounds.Value.Height<cell.Height||bounds.Value!=Fit(i,cell,bounds.Value.Size)){
                notes.Add(Names[i]+"无法安全定位");
                continue;
            }
            var b=bounds.Value;
            if(b!=cell)notes.Add(Names[i]+"受最小尺寸限制");
            if(i==2){
                cells[0].Width=cells[1].Width=Math.Max(0,b.Left-area.Left);
            }
            result[i]=new Target{role=Roles[i],process=win.process,cls=win.cls,tiled=true,
                x=b.X,y=b.Y,w=b.Width,h=b.Height};
        }
        return result.Where(t=>t!=null).ToArray();
    }
    internal const string LayoutMutex=@"Local\PolarisWeComLayout";
    internal void Tile(){HostLease.Try(()=>HostLease.Try(LayoutMutex,TileOwned));}
    void TileOwned(){
        var notes=new List<string>();
        var targets=Arrange(Scan(true),Screen.PrimaryScreen.WorkingArea,Place,notes);
        if(targets.Length>0)Store(targets);
        notice=(targets.Length==0?"未更改锁定":"已平铺锁定 "+targets.Length+" 个窗口")+
            (notes.Count==0?"":"，"+string.Join("，",notes));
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
            var hits=frame.Where(w=>w.Identify(t.tiled)==t.role&&w.process==t.process&&w.cls==t.cls).ToList();
            if(hits.Count!=1)continue;
            var dest=t.Bounds;
            // Wait for the original monitor after a remote display change.
            if(!area(dest).IntersectsWith(dest))continue;
#if LAB22
            if(t.role=="wecom"&&WindowRestorePlan.NeedsSizeOrMove(dest,area(dest)))continue;
#endif
            if(hits[0].box!=dest)move(hits[0],dest);
            if(t.tiled||t.role!="wecom")continue;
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
        HostLease.Try(()=>HostLease.Try(LayoutMutex,()=>Restore(saved,Scan(),b=>Screen.FromRectangle(b).WorkingArea,saved[0].tiled?(Action<Window,Rectangle>)Reposition:Move)));
    }
    static void Reposition(Window w,Rectangle dest){
        var actual=Place(w,dest);
        if(!actual.HasValue||actual.Value==dest)return;
        var fit=Fit(Array.IndexOf(Roles,w.Identify(true)),dest,actual.Value.Size);
        if(actual.Value!=fit)Place(w,fit);
    }
    [StructLayout(LayoutKind.Sequential)]struct Rect {public int l,t,r,b;}
    [StructLayout(LayoutKind.Sequential)]struct Placement {
        public int length,flags,show,minX,minY,maxX,maxY;
        public Rect normal;
    }
    [StructLayout(LayoutKind.Sequential)]struct LastInput {public uint size,time;}
    delegate bool Visitor(IntPtr h,IntPtr arg);
    [DllImport("user32")]static extern bool GetLastInputInfo(ref LastInput input);
    [DllImport("user32")]static extern bool EnumWindows(Visitor visit,IntPtr arg);
    [DllImport("user32")]static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32")]static extern bool IsIconic(IntPtr h);
    [DllImport("user32")]static extern bool IsZoomed(IntPtr h);
    [DllImport("user32")]static extern bool IsHungAppWindow(IntPtr h);
    [DllImport("user32")]static extern bool ShowWindow(IntPtr h,int command);
    [DllImport("user32")]static extern bool GetWindowPlacement(IntPtr h,ref Placement placement);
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
    static Window Inspect(IntPtr h,bool includeMinimized=false){
        uint pid;Rect r;
        bool iconic=IsIconic(h);
        if(!IsWindowVisible(h)||(iconic&&!includeMinimized)||GetWindowThreadProcessId(h,out pid)==0||
            pid==SelfPid)return null;
        var s=new StringBuilder(512);
        if(GetClassName(h,s,512)==0)return null;
        string cls=s.ToString();
        if(cls!="WeWorkWindow"&&cls!="Qt5152QWindowIcon"&&cls!="Qt5152QWindowToolSaveBits"&&
            cls!="CiceroUIWndFrame"&&cls!="SGToolBar")return null;
        if(iconic){
            var p=new Placement{length=Marshal.SizeOf(typeof(Placement))};
            if(!GetWindowPlacement(h,ref p))return null;
            r=p.normal;
        }else if(!GetWindowRect(h,out r))return null;
        if(r.r<=r.l||r.b<=r.t)return null;
        s.Clear();GetWindowText(h,s,512);
        using(var p=Process.GetProcessById((int)pid))
            return new Window{handle=h,pid=pid,iconic=iconic,process=p.ProcessName,cls=cls,title=s.ToString(),
                scale=Math.Max(1,GetDpiForWindow(h)/96.0),box=Rectangle.FromLTRB(r.l,r.t,r.r,r.b)};
    }
    static readonly int SelfPid=Process.GetCurrentProcess().Id;
    static List<Window> Scan(bool includeMinimized=false){
        var result=new List<Window>();
        EnumWindows(delegate(IntPtr h,IntPtr unused){
            try{var w=Inspect(h,includeMinimized);if(w!=null)result.Add(w);}
            catch(ArgumentException){}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
            return true;
        },IntPtr.Zero);
        return result;
    }
    static Rectangle? Place(Window w,Rectangle b){
        var h=w.handle;
        if(IsHungAppWindow(h))return null;
        var fresh=Inspect(h,true);
        if(fresh==null||fresh.pid!=w.pid||fresh.Identify(true)!=w.Identify(true)||fresh.title!=w.title)return null;
        if(fresh.iconic||IsZoomed(h)){
            ShowWindow(h,9); // SW_RESTORE
            if(IsZoomed(h))ShowWindow(h,9);
            fresh=Inspect(h);
            if(fresh==null||fresh.pid!=w.pid||fresh.Identify(true)!=w.Identify(true))return null;
        }
        // Synchronous positioning lets us measure application-enforced minimum sizes.
        Rect r;
        if(!SetWindowPos(h,IntPtr.Zero,b.X,b.Y,b.Width,b.Height,0x10|4)||!GetWindowRect(h,out r))return null;
        return Rectangle.FromLTRB(r.l,r.t,r.r,r.b);
    }
    static void Move(Window w,Rectangle b){
        var fresh=Inspect(w.handle);
        if(fresh==null||fresh.pid!=w.pid||fresh.process!=w.process||fresh.cls!=w.cls||
            fresh.title!=w.title||fresh.box!=w.box)return;
        // Async, preserve activation, visibility and Z order.
        SetWindowPos(w.handle,IntPtr.Zero,b.X,b.Y,b.Width,b.Height,0x4000|0x10|4);
    }
}
