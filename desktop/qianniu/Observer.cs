using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

internal static partial class Probe {
    [DllImport("user32")] static extern int GetSystemMetrics(int index);
    sealed class Window {
        internal IntPtr handle;
        internal int pid;
        internal Rect rect;
        internal string cls,title,process,body="";
        internal double scale;
        internal bool Reception(int screenWidth,int screenHeight) {
            double w=(rect.right-rect.left)/scale,h=(rect.bottom-rect.top)/scale;
            return process!="AliRender" && cls=="Qt5152QWindowIcon" && scale>0 && w>=800 && h>=400 &&
                w/h>=1.25 && w/h<=2.7 && rect.left>=-20*scale &&
                rect.left+rect.right<screenWidth && rect.top+rect.bottom>screenHeight &&
                rect.bottom<=screenHeight+20*scale && !title.Contains("工作台") &&
                (!title.Contains("千牛") || title.Contains("接待") || title.Contains("客服"));
        }
    }

    static object Frame(string mode) {
        bool guard=mode!="--frame";
        var windows=new List<Window>();
        var wecom=new List<Rect>();
        var handles=new List<IntPtr>();
        if(!EnumWindows((h,d)=>{if(IsWindowVisible(h)) handles.Add(h);return true;},IntPtr.Zero))
            throw new InvalidOperationException();
        var ids=new Dictionary<int,string>();
        foreach(string name in guard?new[]{"AliWorkbench","AliRender"}:new[]{"AliWorkbench"})
            foreach(var p in Process.GetProcessesByName(name)) using(p) ids[p.Id]=name;
        foreach(var h in handles) {
            var cls=new StringBuilder(256);
            GetClassName(h,cls,cls.Capacity);
            Rect rect;
            bool visible=GetWindowRect(h,out rect) && rect.Valid && !IsIconic(h);
            if(cls.ToString()=="WeWorkWindow") {
                wecom.Add(visible?rect:new Rect());
                continue;
            }
            int pid=Owner(h);
            if(!visible || !ids.ContainsKey(pid)) continue;
            var title=new StringBuilder(512);
            int length=GetWindowText(h,title,title.Capacity);
            if(guard && (length==title.Capacity-1 || cls.Length==0)) throw new InvalidOperationException("metadata");
            windows.Add(new Window {handle=h,pid=pid,process=ids[pid],cls=cls.ToString(),title=title.ToString(),
                rect=rect,scale=GetDpiForWindow(h)/96.0});
        }
        int width=GetSystemMetrics(0),height=GetSystemMetrics(1);
        var matches=windows.Where(w=>w.Reception(width,height)).ToList();
        var target=matches.Count==1?matches[0]:null;
        string layout=Layout(matches.Select(w=>w.rect).ToList(),wecom);
        bool anyOverlap=Layout(windows.Select(w=>w.rect).ToList(),wecom)=="overlap";
        string risk=windows.Select(w=>guard?PopupRisk(w):Risk(w.title)).FirstOrDefault(r=>r!=null);
        var rows=new List<object>();
        // Check separate dialogs before the embedded modal and buyer strips.
        foreach(var win in windows.OrderBy(w=>w==target)) {
            if(risk!=null) break;
            var r=win.rect;
            if(!guard && win!=target && (r.right-r.left<200*win.scale ||
                r.bottom-r.top<150*win.scale)) continue;
            Rect current;
            if(Owner(win.handle)!=win.pid || !GetWindowRect(win.handle,out current) ||
               !current.Equals(r) || IsIconic(win.handle) || !IsWindowVisible(win.handle))
                throw new InvalidOperationException("stale");
            if(guard && win.scale<=0) throw new InvalidOperationException("dpi");
            if(Capture(win.handle,r,2u,b=>{
                if(guard && win!=target && r.right-r.left<=680*win.scale &&
                   r.bottom-r.top<=500*win.scale) {
                    win.body=ReadRegion(b,new Rectangle(Point.Empty,b.Size));
                    risk=PopupRisk(win);
                } else risk=Scan(b,win.scale,win==target && mode!="--guard-hide",ReadRegion,rows,
                    (bmp,box)=>ReadRegion(bmp,box,true));
            })
                !="non_black") throw new InvalidOperationException("capture");
        }
        var popups=guard?Guard(windows,width,height,mode=="--guard-hide",ref risk,HidePopup):null;
        return new {layout,anyOverlap,rows,reason=risk,matched=matches.Count,popups,
            mutex=ForegroundInput.Dispatch(true,null)};
    }
}
