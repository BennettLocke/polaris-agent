using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Automation;

internal static partial class Probe {
    delegate bool Callback(IntPtr hwnd, IntPtr data);
    [DllImport("user32")] static extern bool EnumWindows(Callback callback, IntPtr data);
    [DllImport("user32")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("user32", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("user32")] static extern bool GetWindowRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32")] static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32")] static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags);

    internal struct Rect {
        public int left, top, right, bottom;
        public bool Valid { get { return right > left && bottom > top; } }
        public long Overlap(Rect b) {
            return (long)Math.Max(0, Math.Min(right,b.right)-Math.Max(left,b.left))
                 * Math.Max(0, Math.Min(bottom,b.bottom)-Math.Max(top,b.top));
        }
    }

    internal static string Layout(List<Rect> q, List<Rect> w) {
        if (q.Any(a => w.Any(b => a.Overlap(b)>0))) return "overlap";
        if (q.Count==0 || w.Count==0 || q.Concat(w).Any(r => !r.Valid)) return "unknown";
        return "separate";
    }

    static readonly string[] Apps = {"Qianniu","AliWorkbench","AliIM","QianNiuPortal","AliWangWang"};
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();

    static object Sample(IntPtr hwnd) {
        // Do not request Name, Value, TextPattern contents or persist identifiers.
        var elapsed=Stopwatch.StartNew();
        var walker = TreeWalker.RawViewWalker;
        var cache=new CacheRequest();
        cache.Add(AutomationElement.ControlTypeProperty);
        cache.Add(AutomationElement.AutomationIdProperty);
        cache.Add(AutomationElement.IsPasswordProperty);
        var nodes = new Queue<AutomationElement>();
        using (cache.Activate()) nodes.Enqueue(AutomationElement.FromHandle(hwnd));
        int count=0;
        bool sessions=false, unread=false, buyer=false, chat=false, input=false, send=false;
        var types = new Dictionary<string,int>();
        while (nodes.Count>0 && count<400 && elapsed.ElapsedMilliseconds<5000) {
            var node = nodes.Dequeue();
            count++;
            var type = node.Cached.ControlType;
            var id = node.Cached.AutomationId.ToLowerInvariant();
            string key = type.ProgrammaticName;
            if (!types.ContainsKey(key)) types[key]=0;
            types[key]++;
            sessions |= type==ControlType.List || id.Contains("session") || id.Contains("conversation");
            unread |= id.Contains("unread") || id.Contains("badge") || id.Contains("reddot");
            buyer |= id.Contains("nick") || id.Contains("buyer");
            chat |= (type==ControlType.Text || type==ControlType.Document)
                    && (id.Contains("chat") || id.Contains("message"));
            input |= type==ControlType.Edit && !node.Cached.IsPassword;
            send |= type==ControlType.Button && id.Contains("send");
            if (count+nodes.Count>=400) continue;
            for (var child=walker.GetFirstChild(node,cache); child!=null; child=walker.GetNextSibling(child,cache)) {
                nodes.Enqueue(child);
                if (count+nodes.Count>=400 || elapsed.ElapsedMilliseconds>=5000) break;
            }
        }
        return new {status="sampled",count,limited=count>=400 || nodes.Count>0,types,sessions,unread,buyer,chat,input,send,
            route=sessions && unread && buyer && chat && input && send ? "UIA优先" : "局部视觉红点兜底"};
    }

    static string Capture(IntPtr hwnd, Rect rect, uint flags, Action<Bitmap> inspect=null) {
        int width=rect.right-rect.left, height=rect.bottom-rect.top;
        if (!rect.Valid || (long)width*height>20000000) return "invalid_size";
        using (var bmp=new Bitmap(width,height)) {
            using (var graphics=Graphics.FromImage(bmp)) {
                var dc=graphics.GetHdc();
                try { if (!PrintWindow(hwnd,dc,flags)) return "failed"; }
                finally { graphics.ReleaseHdc(dc); }
            }
            int bright=0,total=0;
            for (int y=height/10;y<height*9/10;y+=Math.Max(1,height/80))
                for (int x=width/10;x<width*9/10;x+=Math.Max(1,width/80)) {
                    Color pixel=bmp.GetPixel(x,y);
                    if (Math.Max(pixel.R,Math.Max(pixel.G,pixel.B))>12) bright++;
                    total++;
                }
            if (bright*100<=total) return "black";
            if (inspect!=null) inspect(bmp);
            return "non_black";
        }
    }

    static int Owner(IntPtr hwnd) {
        int pid;
        GetWindowThreadProcessId(hwnd,out pid);
        return pid;
    }

    // Isolate blocking UIA providers and synchronous PrintWindow calls.
    static object Inspect(IntPtr hwnd, int pid, string mode) {
        var info=new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName,
            mode+" "+hwnd.ToInt64()+" "+pid) {
            UseShellExecute=false, CreateNoWindow=true, RedirectStandardOutput=true,
            StandardOutputEncoding=Encoding.UTF8
        };
        using (var child=Process.Start(info)) {
            if (!child.WaitForExit(mode=="uia"?7000:3500)) {
                child.Kill();
                return "timeout";
            }
            if (child.ExitCode!=0) return "unavailable";
            return Json.DeserializeObject(child.StandardOutput.ReadToEnd());
        }
    }

    static object Report() {
        var apps=new Dictionary<int,string>();
        foreach (var p in Process.GetProcesses()) using (p) {
            try {
                string name=p.ProcessName;
                if (Apps.Contains(name,StringComparer.OrdinalIgnoreCase)) apps[p.Id]=name;
            } catch (InvalidOperationException) {}
        }
        var windows=new List<object>();
        var q=new List<Rect>();
        var w=new List<Rect>();
        var pairs=new List<object>();
        var handles=new List<IntPtr>();
        if (!EnumWindows((h,d)=>{ if (IsWindowVisible(h)) handles.Add(h); return true; },IntPtr.Zero))
            throw new InvalidOperationException();
        foreach (var h in handles) {
            int pid=Owner(h);
            var cls=new StringBuilder(256);
            GetClassName(h,cls,cls.Capacity);
            bool wecom=cls.ToString()=="WeWorkWindow";
            if (!wecom && !apps.ContainsKey(pid)) continue;
            Rect rect;
            bool visible=GetWindowRect(h,out rect) && rect.Valid && !IsIconic(h);
            (wecom?w:q).Add(visible?rect:new Rect());
            var title=new StringBuilder(256);
            GetWindowText(h,title,title.Capacity);
            string product=wecom?"企业微信":"千牛";
            var sample=!wecom && visible?Inspect(h,pid,"uia"):null;
            var fields=sample as Dictionary<string,object>;
            if (sample is string) fields=new Dictionary<string,object> {
                {"status",sample},{"route","UIA未确认，局部视觉红点兜底"}
            };
            object normal=!wecom && visible?Inspect(h,pid,"normal"):null;
            object full=!wecom && visible?Inspect(h,pid,"full"):null;
            if (fields!=null) {
                Console.Error.WriteLine("千牛窗口 {0}，{1} ({2})，普通 / 完整抓屏 {3} / {4}",
                    q.Count-1,fields["route"],fields["status"],normal,full);
            }
            windows.Add(new {
                index=(wecom?w:q).Count-1,
                pid, process=wecom?"WXWork":apps[pid], hwnd=h.ToInt64(), windowClass=cls.ToString(),
                title=title.ToString().Contains(product)?product+"…":"[已隐藏]",
                dpi=GetDpiForWindow(h), rect, visible,
                uia=fields,
                printWindow=normal,renderFullContent=full
            });
        }
        for (int i=0;i<q.Count;i++)
            for (int j=0;j<w.Count;j++)
                pairs.Add(new {qianniu=i,wecom=j,pixels=q[i].Overlap(w[j])});
        string layout=Layout(q,w);
        string summary=String.Format("千牛进程 {0}，千牛窗口 {1}，企微窗口 {2}。",apps.Count,q.Count,w.Count)
            + (layout=="overlap"?"有重叠，请左右分屏并留出间距后重测。":
               layout=="separate"?"两侧矩形无重叠，请人工确认聊天区无遮挡。":"无法确认分屏，请打开并还原两侧窗口后重测。");
        Console.Error.WriteLine(summary);
        return new {summary,layout,pairs,processes=apps.Select(a=>new {pid=a.Key,name=a.Value}),windows};
    }

    static int Main(string[] args) {
        Console.OutputEncoding=new UTF8Encoding(false);
        try {
#if OBSERVER
            if (args.Length==1 && args[0]=="--ocr-test") {
                OcrSmoke();
                return 0;
            }
            if (args.Length==1 && args[0]=="--self-test") VisualTests();
#endif
            if (args.Length==1 && args[0]=="--self-test") return Checks.Run();
            if (args.Length==2 && args[0]=="--test-timeout" && args[1].StartsWith(@"Local\PolarisTest-"))
                return ForegroundInput.Run(args[1],100,150,()=>System.Threading.Thread.Sleep(2000))?5:6;
            if (!SetProcessDpiAwarenessContext(new IntPtr(-4))) return 2;
#if OBSERVER
            if(args.Length==1 && args[0]=="--reception") {
                var req=Json.Deserialize<Request>(Console.ReadLine());
                Console.WriteLine(Json.Serialize(Frame("--frame",req)));
                return 0;
            }
            if (args.Length==1 && (args[0]=="--frame" || args[0]=="--guard-plan" || args[0]=="--guard-hide")) {
                Console.WriteLine(Json.Serialize(Frame(args[0])));
                return 0;
            }
#endif
            if (args.Length==3) {
                var h=new IntPtr(long.Parse(args[1]));
                int pid=int.Parse(args[2]);
                Rect rect;
                if (Owner(h)!=pid || !Apps.Contains(Process.GetProcessById(pid).ProcessName,
                    StringComparer.OrdinalIgnoreCase) || !IsWindowVisible(h) || IsIconic(h)
                    || !GetWindowRect(h,out rect)) return 3;
                Console.WriteLine(Json.Serialize(args[0]=="uia"?Sample(h):Capture(h,rect,args[0]=="full"?2u:0u)));
                return 0;
            }
            if (args.Length!=0) return 1;
            Console.WriteLine(Json.Serialize(Report()));
            return 0;
        } catch (Exception e) {
            Console.Error.WriteLine(e.GetType().Name);
            return 4;
        }
    }
}
