using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Automation;
using System.Runtime.InteropServices.WindowsRuntime;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;

internal static partial class Probe {
    sealed class Request {
        public string op{get;set;}
        public string buyer{get;set;}
        public string message{get;set;}
        public string round{get;set;}
        public string target{get;set;}
    }
    [StructLayout(LayoutKind.Sequential)] struct InputTime { public uint size,time; }
    [DllImport("user32")] static extern bool GetLastInputInfo(ref InputTime info);
    [DllImport("user32")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32")] static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32")] static extern bool ScreenToClient(IntPtr h,ref Point p);
    [DllImport("user32")] static extern IntPtr SendMessageTimeout(IntPtr h,uint msg,
        IntPtr w,IntPtr l,uint flags,uint timeout,out IntPtr result);
    static uint IdleStamp() {
        var i=new InputTime{size=8};
        return GetLastInputInfo(ref i) && unchecked((uint)Environment.TickCount-i.time)>=3000?i.time:0;
    }
    static void Clip(Bitmap b,Rect r,Rectangle area) {
        var v=Visible(r,area);
        if(v.IsEmpty)throw new InvalidOperationException();
        // Preserve native ROI coordinates while excluding every off-screen pixel.
        v.Offset(-r.left,-r.top);
        using(var g=Graphics.FromImage(b)) {
            g.ExcludeClip(v);
            g.FillRectangle(Brushes.White,0,0,b.Width,b.Height);
        }
    }
    static string ChatNick(string url) {
        Uri u;
        if(!Uri.TryCreate(url,UriKind.Absolute,out u))return "";
        var values=u.Query.TrimStart('?').Split('&').Where(x=>x.StartsWith("chatNick=",StringComparison.Ordinal)).ToArray();
        if(values.Length!=1)return "";
        string value=Uri.UnescapeDataString(values[0].Substring(9));
        return value.StartsWith("cntaobao",StringComparison.Ordinal)?value.Substring(8):"";
    }
    static string[] Identity(Window w) {
        var root=AutomationElement.FromHandle(w.handle);
        var docs=root.FindAll(TreeScope.Descendants,new PropertyCondition(
            AutomationElement.ControlTypeProperty,ControlType.Document));
        var identities=new List<string[]>();
        foreach(AutomationElement d in docs) {
            var b=d.Current.BoundingRectangle;
            if(d.Current.IsOffscreen || Math.Abs(b.Left-w.rect.left-828)>40 || b.Width<400)continue;
            object pattern;
            if(!d.TryGetCurrentPattern(ValuePattern.Pattern,out pattern))continue;
            string nick=ChatNick(((ValuePattern)pattern).Current.Value);
            if(nick.Length==0)continue;
            var groups=d.FindAll(TreeScope.Descendants,new PropertyCondition(
                AutomationElement.ControlTypeProperty,ControlType.Group));
            foreach(AutomationElement g in groups) {
                string name=g.Current.Name;
                if(!g.Current.IsOffscreen && name.StartsWith("买家昵称 ",StringComparison.Ordinal))
                    identities.Add(new[]{name.Substring(5).Trim(),nick});
            }
        }
        return identities.Count==1?identities[0]:new[]{"",""};
    }
    sealed class Line {
        internal string text;
        internal int x,y,right;
        internal int Center { get{return (x+right)/2;} }
    }
    static List<Line> Lines(Bitmap source,Rectangle box) {
        var engine=OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language("zh-Hans-CN"));
        if(engine==null)throw new InvalidOperationException("OCR language");
        using(var rgb=source.Clone(box,System.Drawing.Imaging.PixelFormat.Format24bppRgb))
        using(var image=new Bitmap(rgb,box.Width*2,box.Height*2)) {
            int stride;
            using(var sw=SoftwareBitmap.CreateCopyFromBuffer(CopyBgra(image,out stride).AsBuffer(),
                BitmapPixelFormat.Bgra8,image.Width,image.Height,BitmapAlphaMode.Ignore)) {
                var result=engine.RecognizeAsync(sw).AsTask().GetAwaiter().GetResult();
                return result.Lines.Where(l=>l.Words.Count>0).Select(l=>new Line{
                    text=Compact(l.Text),x=(int)l.Words.Min(a=>a.BoundingRect.Left)/2+box.X,
                    right=(int)l.Words.Max(a=>a.BoundingRect.Right)/2+box.X,
                    y=(int)l.Words.Average(a=>a.BoundingRect.Top+a.BoundingRect.Height/2)/2+box.Y
                }).OrderBy(l=>l.y).ToList();
            }
        }
    }
    static bool Buyer(Line l) {
        return l!=null && l.x<430 && l.Center<535 &&
            !Has(l.text,"系统","已读","转交","接待","撤回","历史消息");
    }
    static bool RightReply(Line l) { return l!=null && l.x>563 && l.right>710; }
    static bool Served(List<Line> chat) {
        // Lines are sorted by OCR midpoint, oldest first.
        var latest=chat.LastOrDefault(Buyer);
        return latest!=null && chat.Any(l=>l.y>latest.y && RightReply(l));
    }
    static bool Fresh(string s,DateTime now) {
        DateTime stamp;
        if(!DateTime.TryParseExact(s,new[]{"HH:mm","HH:mm:ss"},System.Globalization.CultureInfo.InvariantCulture,
            System.Globalization.DateTimeStyles.None,out stamp))return false;
        return stamp<=now && (now-stamp).TotalSeconds<=120;
    }
    static bool ColorMark(Bitmap b,Rectangle box,bool blue) {
        int count=0;
        box.Intersect(new Rectangle(Point.Empty,b.Size));
        for(int y=box.Top;y<box.Bottom;y++)for(int x=box.Left;x<box.Right;x++) {
            var c=b.GetPixel(x,y);
            if(blue?c.B>170&&c.B-c.R>75&&c.B-c.G>15:c.R>175&&c.R-c.G>70&&c.R-c.B>65)
                if(++count>=8)return true;
        }
        return false;
    }
    // Radial template for the circular transfer icon, plus its inner arrow.
    static bool TransferIcon(Bitmap b,Point p) {
        Func<int,int,bool> ink=(x,y)=>{
            var c=b.GetPixel(p.X+x,p.Y+y);
            return c.R+c.G+c.B<600;
        };
        for(int r=7;r<=12;r++) {
            int hits=0;
            for(int i=0;i<16;i++) {
                double a=i*Math.PI/8;
                if(Enumerable.Range(r-1,3).Any(k=>ink((int)Math.Round(k*Math.Cos(a)),
                    (int)Math.Round(k*Math.Sin(a)))))hits++;
            }
            if(hits>=12 && Enumerable.Range(-3,7).Any(y=>ink(3,y)&&ink(2,y-1)&&ink(2,y+1))
                && Enumerable.Range(-3,7).Any(y=>ink(-3,y)))return true;
        }
        return false;
    }
    static bool Same(Window w,uint stamp) {
        Rect r;
        return HostLease.Armed() && stamp!=0 && IdleStamp()==stamp && Owner(w.handle)==w.pid &&
            IsWindowVisible(w.handle)&&!IsIconic(w.handle)&&GetWindowRect(w.handle,out r)&&r.Equals(w.rect);
    }
    static void Message(Window w,IntPtr h,uint msg,int key,int pos,uint stamp) {
        IntPtr result;
        if(!Same(w,stamp)||Owner(h)!=w.pid||Owner(GetForegroundWindow())!=w.pid||
           SendMessageTimeout(h,msg,new IntPtr(key),new IntPtr(pos),0x22,200,out result)==IntPtr.Zero)
            throw new InvalidOperationException("focus");
    }
    static void Click(Window w,Point point,uint stamp,bool activate,bool popup) {
        if(!Same(w,stamp))throw new InvalidOperationException();
        if(activate && GetForegroundWindow()!=w.handle && !SetForegroundWindow(w.handle))
            throw new InvalidOperationException();
        var h=WindowFromPoint(point);
        if((!popup && GetForegroundWindow()!=w.handle)||GetAncestor(h,2)!=GetForegroundWindow()
            || !ScreenToClient(h,ref point))throw new InvalidOperationException();
        int pos=point.X|(point.Y<<16);
        Message(w,h,0x201,1,pos,stamp);
        Message(w,h,0x202,0,pos,stamp);
    }
    static Rectangle Pane(Window w) {
        var filter=new AndCondition(new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Pane),
            new PropertyCondition(AutomationElement.NameProperty,"千牛工作台"),
            new PropertyCondition(AutomationElement.ProcessIdProperty,w.pid));
        var panes=AutomationElement.FromHandle(w.handle).FindAll(TreeScope.Descendants,filter)
            .Cast<AutomationElement>().Concat(AutomationElement.RootElement.FindAll(TreeScope.Children,filter)
            .Cast<AutomationElement>()).Where(e=>!e.Current.IsOffscreen).Select(e=>e.Current.BoundingRectangle)
            .Where(r=>Math.Abs(r.Width-356)<20&&Math.Abs(r.Height-436)<25&&
                Math.Abs(r.X-w.rect.left-704)<30&&Math.Abs(r.Y-w.rect.top-116)<30).Distinct().ToList();
        if(panes.Count!=1)return Rectangle.Empty;
        var p=panes[0];
        return new Rectangle((int)p.X,(int)p.Y,(int)p.Width,(int)p.Height);
    }
    static object Popup(Window w,Request req,uint stamp) {
        var pane=Pane(w);
        if(pane.IsEmpty||!Visible(w.rect,System.Windows.Forms.Screen.PrimaryScreen.WorkingArea).Contains(pane)
            ||Owner(GetForegroundWindow())!=w.pid)return new {blocked=true};
        using(var b=new Bitmap(pane.Width,pane.Height)) {
            using(var g=Graphics.FromImage(b))g.CopyFromScreen(pane.Location,Point.Empty,pane.Size);
            var lines=Lines(b,new Rectangle(Point.Empty,b.Size));
            var all=String.Join("",lines.Select(l=>l.text));
            if(Risk(all)!=null)return new {reason=Risk(all)};
            if(!all.Contains("转交到人")||!all.Contains("在线人数"))return new {blocked=true};
            if(req.op=="cancel") {
                // Targeted Escape only to the verified foreground pane, never global input.
                return new {blocked=!ForegroundInput.RunInHelper(()=>{
                    var h=GetForegroundWindow();
                    if(h!=w.handle && GetAncestor(h,3)!=w.handle)throw new InvalidOperationException();
                    Message(w,h,0x100,27,1,stamp);
                    if(GetForegroundWindow()==h)Message(w,h,0x101,27,1,stamp);
                })};
            }
            var rows=lines.Where(l=>l.text==req.target && l.y>40 && l.x<235).ToList();
            bool online=rows.Count==1 && ColorMark(b,new Rectangle(Math.Max(235,rows[0].right+3),
                rows[0].y-10,105,20),true);
            if(req.op=="popup")return new {matches=rows.Count,online};
            if(!online)return new {blocked=true};
            return new {blocked=!ForegroundInput.RunInHelper(()=>Click(w,
                new Point(pane.X+rows[0].Center,pane.Y+rows[0].y),stamp,false,true))};
        }
    }
    static object ReceptionStep(Request req,Window w,List<object> rows,Rectangle area) {
        uint stamp=IdleStamp();
        var r=w.rect;
        if(w.title!="肆计包装:北极星-接待中心" || w.scale!=1 || r.right-r.left!=1310 ||
            r.bottom-r.top!=728 || Visible(r,area).Height!=728) {
            if(req.op=="frame")return SkipFrame("window_geometry","separate",false,1,w);
            return new {blocked=true};
        }
        if(req.op=="frame") {
            // The tiled WeCom window normally owns focus between transactions.
            var foreground=GetForegroundWindow();
            var cls=new System.Text.StringBuilder(256);
            GetClassName(foreground,cls,cls.Capacity);
            if(foreground!=w.handle && cls.ToString()!="WeWorkWindow")
                return SkipFrame("focus","separate",false,1,w);
            if(rows.Any(row=> {
                var point=new Point(r.left+160,r.top+(int)row.GetType().GetProperty("y").GetValue(row,null)+8);
                return GetAncestor(WindowFromPoint(point),2)!=w.handle;
            }))return SkipFrame("occluded","separate",false,1,w);
            if(!ForegroundInput.Run(ForegroundInput.Name,0,2500,()=>{}))
                return SkipFrame("lock_busy","separate",false,1,w);
            return new {layout="separate",anyOverlap=false,matched=1,
                shop="肆计包装",agent="北极星",rows,idle=stamp!=0};
        }
        if(!Same(w,stamp))return new {blocked=true};
        if(req.op=="select") {
            var matchedRows=rows.Select(o=>Json.Deserialize<Dictionary<string,object>>(Json.Serialize(o)))
                .Where(o=>(string)o["buyer"]==req.buyer).ToList();
            if(matchedRows.Count!=1)return new {blocked=true};
            var row=matchedRows[0];
            if(!ForegroundInput.RunInHelper(()=>Click(w,
                new Point(r.left+160,r.top+(int)row["y"]+8),stamp,true,false)))
                return new {skip_reason="lock_busy"};
            return new {blocked=false};
        }
        Thread.Sleep(240);
        if(req.op=="popup"||req.op=="transfer"||req.op=="cancel")return Popup(w,req,stamp);
        if(GetForegroundWindow()!=w.handle)return new {blocked=true};
        var id=Identity(w);
        if(req.op!="receipt" && (id[0]!=req.buyer||id[1]!=req.buyer))return new {blocked=true};
        object answer=null;
        bool typed=false;
        if(Capture(w.handle,r,2u,b=>{
            Clip(b,r,area);
            var chat=Lines(b,new Rectangle(310,151,506,391));
            var list=Lines(b,new Rectangle(115,201,158,502));
            var header=Compact(ReadRegion(b,new Rectangle(307,97,340,45)));
            var draft=Compact(ReadRegion(b,new Rectangle(310,585,498,95)));
            string risk=Risk(header+draft+String.Join("",chat.Select(l=>l.text)));
            if(risk!=null){answer=new {reason=risk};return;}
            bool listed=list.Count(l=>l.text==req.buyer)==1;
            bool gone=list.Count>0&&!list.Any(l=>l.text.Contains(req.buyer));
            var systems=chat.Where(l=>Math.Abs(l.Center-563)<35).Select(l=>l.text).ToList();
            var last=chat.LastOrDefault();
            var clock=systems.LastOrDefault(s=>Fresh(s,DateTime.Now));
            string round=clock==null?"":DateTime.Today.ToString("yyyyMMdd")+"-"+clock;
            bool right=RightReply(last);
            bool inbound=Buyer(last);
            bool single=header.Contains(req.buyer)&&!Has(header,"群聊","群成员","历史消息");
            bool served=Served(chat);
            bool red=ColorMark(b,new Rectangle(500,151,315,391),false);
            int bubbles=chat.Count(l=>RightReply(l)&&l.text=="在的亲亲");
            if(req.op=="chat"||req.op=="receipt") {
                answer=new {nickname=id[0],chatNick=id[1],single,served,fresh=clock!=null,round,
                    message=last==null?"":last.text,text=last==null?"":last.text,draft,bubbles,red,
                    last=right?"right":inbound?"buyer":"other",systems,listed,gone,listReadable=list.Count>0};
                return;
            }
            if(!single||!listed||draft!=""||last==null||red)return;
            if(req.op=="reply" && inbound&&!served&&round!=""&&round==req.round&&last.text==req.message) {
                typed=ForegroundInput.RunInHelper(()=>{
                    Click(w,new Point(r.left+400,r.top+620),stamp,false,false);
                    foreach(char c in "在的亲亲")Message(w,w.handle,0x102,c,1,stamp);
                });
                answer=new {blocked=!typed};
            } else if(req.op=="open" && right && last.text=="在的亲亲"&&TransferIcon(b,new Point(723,120))) {
                answer=new {blocked=!ForegroundInput.RunInHelper(()=>Click(w,
                    new Point(r.left+723,r.top+120),stamp,false,false))};
            }
        })!="non_black"||answer==null)return new {blocked=true};
        if(req.op=="reply" && typed) {
            if(!Same(w,stamp) || GetForegroundWindow()!=w.handle ||
                !Identity(w).All(n=>n==req.buyer))return new {blocked=true};
            bool ready=false;
            if(Capture(w.handle,r,2u,b=>{
                Clip(b,r,area);
                ready=Compact(ReadRegion(b,new Rectangle(310,585,498,95)))=="在的亲亲";
            })!="non_black" || !ready)return new {blocked=true};
            return new {blocked=!ForegroundInput.RunInHelper(()=>{
                if(GetForegroundWindow()!=w.handle)throw new InvalidOperationException();
                Message(w,w.handle,0x100,13,1,stamp);
                Message(w,w.handle,0x101,13,1,stamp);
            })};
        }
        return answer;
    }
}
