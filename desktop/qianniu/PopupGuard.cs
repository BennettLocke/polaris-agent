using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

internal static partial class Probe {
    [DllImport("user32")] static extern IntPtr GetAncestor(IntPtr h,uint flags);
    [DllImport("user32")] static extern bool SetWindowPos(IntPtr h,IntPtr after,
        int x,int y,int width,int height,uint flags);

    static bool Has(string s,params string[] words) {
        return words.Any(word=>s.IndexOf(word,StringComparison.OrdinalIgnoreCase)>=0);
    }
    static string Compact(string s) {
        return String.Concat(s.Where(c=>!Char.IsWhiteSpace(c)));
    }
    static string PopupRisk(Window w) {
        string s=Compact(w.cls+"|"+w.title+"|"+w.body);
        return Risk(s) ?? (Has(s,"captcha","slider","securitycheck","安全检查","人机验证",
            "验证身份","滑动验证","风险验证","登录验证","安全认证")?"security_popup":
            Has(s,"登录超时","请登录","请先登录","loginexpired")?"offline":null);
    }
    static string Category(string text) {
        string s=Compact(text);
        if(Has(s,"工作台","Reception","接待","客服","北极星","Polaris","WeWorkWindow","WXWork","企业微信"))
            return "main_window";
        if(Has(s,"消息通知","新订单","待付款")) return "notice";
        if(Has(s,"个账号","个联系人","超时","新消息")) return "reminder";
        return s.Length==0?"empty":"other";
    }
    static bool HasSafetyKeyword(string text) {
        return Has(text,"验证","登录","密码","滑动","校验");
    }
    static bool IsProtectedMainWindow(Window w,int width,int height) {
        if((w.process!="AliWorkbench" && w.process!="AliRender") || !w.rect.Valid || w.scale<=0)
            return true;
        if(w.Reception(width,height)) return true;
        double x=(w.rect.right-w.rect.left)/w.scale,y=(w.rect.bottom-w.rect.top)/w.scale;
        if(x>=800 || y>500) return true;
        string meta=Compact(w.cls+"|"+w.title);
        return Has(meta,"工作台","Reception","接待","客服","北极星","Polaris","WeWorkWindow","WXWork","企业微信");
    }
    static string MatchPopup(Window w,int width,int height) {
        if(IsProtectedMainWindow(w,width,height) || PopupRisk(w)!=null) return null;
        var r=w.rect;
        double dx=(width-r.right)/w.scale,dy=(height-r.bottom)/w.scale;
        double x=(r.right-r.left)/w.scale,y=(r.bottom-r.top)/w.scale;
        if(x<160 || x>720 || y<40 || y>500 || x>=width/w.scale*.75 ||
           y>=height/w.scale*.75 || r.left<0 || r.top<0 || dx<0 || dy<0) return null;
        string text=Compact(w.title+"|"+w.body);
        if(HasSafetyKeyword(text)) return null;
        if(w.cls=="Qt5152QWindowToolSaveBits" && dx<=120 && dy<=180 && x<=480 && y>=80 && y<=240 &&
           Has(text,"个账号","个联系人","超时","新消息")) return "corner_toast";
        if((w.cls=="Qt5152QWindowIcon" || w.cls=="Qt5152QWindowToolSaveBits") &&
           x>=260 && x<=720 && y>=150 && y<=500 &&
           Math.Abs(r.left+r.right-width)<=width*.22 &&
           Math.Abs(r.top+r.bottom-height)<=height*.24 &&
           Has(text,"消息通知","新订单","待付款")) return "center_notice";
        if(w.cls=="Qt5152QWindowToolSaveBits" && r.left>=width*.4 && r.top<=180*w.scale &&
           x>=240 && x<=500 && y>=60 && y<=180 && x/y>=2 && x/y<=6) return "floating_bar";
        return null;
    }

    // Ignore only a ticking timeout counter, never a changed prompt.
    static bool SameContent(Window w,string body) {
        string original=w.body;
        w.body=body;
        const string counter=@"(超时)\d+(秒)";
        return Regex.Replace(Compact(original),counter,"$1$2")==
               Regex.Replace(Compact(body),counter,"$1$2");
    }

    // EnumWindows supplied top-level handles. Recheck identity immediately before hiding.
    static bool HidePopup(Window w) {
        IntPtr h=w.handle;
        // A dialog may replace its content without changing its HWND or caption.
        if(Owner(h)!=w.pid || !IsWindowVisible(h) || IsIconic(h)) return false;
        string body=null;
        if(Capture(h,w.rect,2u,b=>body=ReadRegion(b,new System.Drawing.Rectangle(
            System.Drawing.Point.Empty,b.Size)))!="non_black" || !SameContent(w,body)) return false;
        if(PopupRisk(w)!=null || HasSafetyKeyword(Compact(w.title+"|"+w.body))) return false;
        var cls=new StringBuilder(256);
        var title=new StringBuilder(512);
        Rect rect;
        using(var p=Process.GetProcessById(w.pid))
            if(!String.Equals(p.ProcessName,w.process,StringComparison.OrdinalIgnoreCase)) return false;
        if(GetAncestor(h,2)!=h || !IsWindowVisible(h) || IsIconic(h) ||
           GetClassName(h,cls,cls.Capacity)==0 || cls.ToString()!=w.cls ||
           GetWindowText(h,title,title.Capacity)==title.Capacity-1 || title.ToString()!=w.title ||
           GetDpiForWindow(h)/96.0!=w.scale || !GetWindowRect(h,out rect) ||
           !rect.Equals(w.rect) || Owner(h)!=w.pid) return false;
        const uint hide=0x80,noActivate=0x10,noZOrder=4,noMove=2,noSize=1;
        return SetWindowPos(h,IntPtr.Zero,0,0,0,0,hide|noActivate|noZOrder|noMove|noSize)
            && !IsWindowVisible(h);
    }

    static List<object> Guard(List<Window> windows,int width,int height,bool apply,
                              ref string risk,Func<Window,bool> hide) {
        // Finish safety checks across the entire frame before any mutation.
        risk=risk ?? windows.Select(PopupRisk).FirstOrDefault(s=>s!=null);
        var events=new List<object>();
        foreach(var w in windows) {
            string kind=MatchPopup(w,width,height);
            string action="skipped_protected",reason=risk ?? "outside_allowlist";
            if(kind!=null && risk==null) {
                reason=kind=="floating_bar"?"tool_top_right":
                    kind=="center_notice"?"notice_centered":"reminder_bottom_right";
                action="would_clean";
                if(apply) {
                    try { action=hide(w)?"cleaned":"skipped_protected"; }
                    catch(ArgumentException) { action="skipped_protected"; }
                    if(action!="cleaned") {
                        risk=PopupRisk(w);
                        reason=risk ?? "stale_or_hide_failed";
                    }
                }
            }
            events.Add(new {action,reason,window_class=w.cls,title_category=Category(w.title),
                rect=w.rect,popup_type=kind});
        }
        return events;
    }
}
