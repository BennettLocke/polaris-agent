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
                w/h>=1.25 && w/h<=2.7 && rect.left>=-64*scale && rect.right<=screenWidth &&
                rect.left+rect.right<screenWidth && rect.top+rect.bottom>screenHeight &&
                rect.bottom<=screenHeight+20*scale && !title.Contains("工作台") &&
                (!title.Contains("千牛") || title.Contains("接待") || title.Contains("客服"));
        }
    }

    static Rectangle Visible(Rect r,Rectangle area) {
        return Rectangle.Intersect(Rectangle.FromLTRB(r.left,r.top,r.right,r.bottom),area);
    }

    static bool ShouldReadPopupBody(Window win,Window target,bool guard) {
        if(!guard || win==target || win.scale<=0) return false;
        double x=(win.rect.right-win.rect.left)/win.scale;
        double y=(win.rect.bottom-win.rect.top)/win.scale;
        if(x>720 || y>500) return false;
        return y>=150 || (win.cls=="Qt5152QWindowToolSaveBits" && y>=60);
    }

    static bool AnyOverlap(IEnumerable<Window> windows,List<Rect> wecom) {
        return Layout(windows.Select(w=>w.rect).ToList(),wecom)=="overlap";
    }

    static object SkipFrame(string skip_reason,string layout,bool anyOverlap,int matched,Window w) {
        return new {skip_reason,layout,anyOverlap,matched,
            rect=w==null?null:new[]{w.rect.left,w.rect.top,w.rect.right,w.rect.bottom},
            scale=w==null?0:w.scale};
    }

    static object Frame(string mode,Request request=null) {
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
        var area=System.Windows.Forms.Screen.PrimaryScreen.WorkingArea;
        var matches=windows.Where(w=>w.Reception(width,height) && w.rect.right<=area.Right).ToList();
        var target=matches.Count==1?matches[0]:null;
        string layout=Layout(matches.Select(w=>w.rect).ToList(),wecom);
        bool anyOverlap=AnyOverlap(windows,wecom);
        string risk=windows.Select(w=>guard?PopupRisk(w):Risk(w.title)).FirstOrDefault(r=>r!=null);
        var rows=new List<object>();
        bool sampling=request!=null && request.op=="frame";
        Func<string,object> skip=why=>SkipFrame(why,layout,anyOverlap,matches.Count,target);
        // Check separate dialogs before the embedded modal and buyer strips.
        foreach(var win in windows.OrderBy(w=>w==target)) {
            if(risk!=null) break;
            var r=win.rect;
            if(!guard && win!=target && (r.right-r.left<200*win.scale ||
                r.bottom-r.top<150*win.scale) &&
                !(win.cls=="Qt5152QWindowToolSaveBits" && r.bottom-r.top>=80*win.scale)) continue;
            Rect current;
            if(Owner(win.handle)!=win.pid || !GetWindowRect(win.handle,out current) ||
               !current.Equals(r) || IsIconic(win.handle) || !IsWindowVisible(win.handle))
            {
                if(sampling)return skip("window_changed");
                throw new InvalidOperationException("stale");
            }
            if(guard && win.scale<=0) throw new InvalidOperationException("dpi");
            if(request!=null && win==target && request.op!="frame" && request.op!="select") continue;
            if(Capture(win.handle,r,2u,b=>{
                if(win==target) Clip(b,r,area);
                if(ShouldReadPopupBody(win,target,guard)) {
                    win.body=ReadRegion(b,new Rectangle(Point.Empty,b.Size));
                    risk=PopupRisk(win);
                } else risk=Scan(b,win.scale,win==target,ReadRegion,rows,
                    (bmp,box)=>ReadRegion(bmp,box,true));
            })
                !="non_black") {
                if(sampling && risk==null)return skip("capture_unavailable");
                throw new InvalidOperationException("capture");
            }
        }
        if(request!=null) {
            if(sampling && risk==null) {
                if(target==null)return skip("window_count");
                if(anyOverlap)return skip("overlap");
                if(layout!="separate")return skip("layout");
            }
            if(risk!=null || layout!="separate" || anyOverlap || target==null)
                return new {reason=risk,blocked=true};
            return ReceptionStep(request,target,rows,area);
        }
        var hidden=new HashSet<Window>();
        var popups=guard?Guard(windows,width,height,mode=="--guard-hide",ref risk,w=>{
            bool ok=false;
            HostLease.Try(()=>ok=HidePopup(w));
            if(ok) hidden.Add(w);
            return ok;
        }):null;
        if(hidden.Count>0) {
            var remaining=windows.Where(w=>!hidden.Contains(w)).ToList();
            matches=remaining.Where(w=>w.Reception(width,height) && w.rect.right<=area.Right).ToList();
            target=matches.Count==1?matches[0]:null;
            layout=Layout(matches.Select(w=>w.rect).ToList(),wecom);
            anyOverlap=AnyOverlap(remaining,wecom);
            rows.Clear();
            if(risk==null && target!=null) {
                var r=target.rect;
                Rect current;
                if(Owner(target.handle)!=target.pid || !GetWindowRect(target.handle,out current) ||
                   !current.Equals(r) || IsIconic(target.handle) || !IsWindowVisible(target.handle))
                    throw new InvalidOperationException("stale");
                if(Capture(target.handle,r,2u,b=>{ Clip(b,r,area);risk=Scan(b,target.scale,true,ReadRegion,rows,
                    (bmp,box)=>ReadRegion(bmp,box,true));})!="non_black")
                    throw new InvalidOperationException("capture");
            }
        }
        if(risk!=null) rows.Clear();
        return new {layout,anyOverlap,rows,reason=risk,matched=matches.Count,popups,
            mutex=ForegroundInput.Dispatch(true,null)};
    }
}
