using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Text;
using System.Linq;

internal static partial class Probe {
    static void VerifyBuyerOcr(string expected, float size, GraphicsUnit unit, TextRenderingHint hint, Color fg, Color bg) {
        using(var b=new Bitmap(380,360))
        using(var font=new Font("Microsoft YaHei",size,unit))
        using(var brush=new SolidBrush(fg)) {
            b.SetResolution(96,96);
            using(var g=Graphics.FromImage(b)) {
                g.Clear(bg);
                g.TextRenderingHint=hint;
                g.FillEllipse(Brushes.Red,105,278,12,12);
                g.DrawString(expected,font,brush,120,274);
                g.DrawString("30秒",font,Brushes.Gray,250,274);
            }
            var rows=new List<object>();
            Verify(Scan(b,1.0,true,ReadRegion,rows,(bmp,box)=>ReadRegion(bmp,box,true))==null);
            var row=rows.Single();
            string actual=(string)row.GetType().GetProperty("buyer").GetValue(row,null);
            if(actual!=expected || actual=="尧心茗苑")
                throw new InvalidOperationException("buyer ocr mismatch: "+actual);
        }
    }

    static void OcrSmoke() {
        // 96 DPI Qianniu chat-list nickname regression: 9pt (12px) & 14px on white and light gray.
        VerifyBuyerOcr("茶沁茗苑",9f,GraphicsUnit.Point,TextRenderingHint.AntiAlias,Color.Black,Color.White);
        VerifyBuyerOcr("茶沁茗苑",12f,GraphicsUnit.Pixel,TextRenderingHint.AntiAlias,
            Color.FromArgb(51,51,51),Color.FromArgb(245,245,245));
        VerifyBuyerOcr("茶沁茗苑",14f,GraphicsUnit.Pixel,TextRenderingHint.ClearTypeGridFit,
            Color.FromArgb(51,51,51),Color.FromArgb(245,245,245));
        using(var blank=new Bitmap(380,360)) {
            blank.SetResolution(96,96);
            using(var g=Graphics.FromImage(blank)) g.Clear(Color.FromArgb(245,245,245));
            Verify(BuyerName(ReadRegion(blank,new Rectangle(118,272,127,27),true))=="");
        }
        using(var b=new Bitmap(400,120))
        using(var font=new Font("Microsoft YaHei",14f,GraphicsUnit.Pixel)) {
            b.SetResolution(96,96);
            using(var g=Graphics.FromImage(b)) {
                g.Clear(Color.White);
                g.TextRenderingHint=TextRenderingHint.ClearTypeGridFit;
                g.DrawString("1个账号·1个联系人",font,Brushes.Black,16,24);
                g.DrawString("超时 123 秒",font,Brushes.Black,16,64);
            }
            var toast=new Window {process="AliWorkbench",cls="Qt5152QWindowToolSaveBits",title="",scale=1,
                rect=new Rect {left=2160,top=1280,right=2560,bottom=1400}};
            toast.body=ReadRegion(b,new Rectangle(0,0,b.Width,b.Height));
            Verify(MatchPopup(toast,2560,1440)=="corner_toast");
        }
        using(var b=new Bitmap(450,110))
        using(var font=new Font("Microsoft YaHei",30)) {
            using(var g=Graphics.FromImage(b)) {
                g.Clear(Color.White);
                g.DrawString("阿里安全验证",font,Brushes.Black,12,18);
            }
            Verify(Risk(ReadRegion(b,new Rectangle(0,0,b.Width,b.Height)))=="security_popup");
            Console.WriteLine("Local WinRT Chinese OCR passed");
        }
    }
    static void Verify(bool ok) {
        if(!ok) throw new InvalidOperationException("vision test");
    }
    static void VisualTests() {
        var history=new List<Line>{
            new Line{x=640,right=795,y=175,text="在的亲亲"},
            new Line{x=320,right=420,y=480,text="你好在吗"}
        };
        Verify(!Served(history));
        history.Add(new Line{x=650,right=795,y=525,text="您好"});
        Verify(Served(history));
        var skipped=Json.Serialize(SkipFrame("overlap","overlap",true,1,new Window{scale=1}));
        Verify(skipped.Contains("skip_reason") && skipped.Contains("rect") && !skipped.Contains("blocked"));
        PopupTests();
        var win=new Window {cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=0,top=750,right=1310,bottom=1427}};
        Verify(win.Reception(2560,1440));
        win.title="千牛工作台";
        Verify(!win.Reception(2560,1440));
        win.title="客服接待";
        win.rect.top=0; win.rect.bottom=680;
        Verify(!win.Reception(2560,1440));
        win.cls="Qt5152QWindowToolSaveBits";
        win.rect.top=750; win.rect.bottom=1427;
        Verify(!win.Reception(2560,1440));
        Verify(Risk("阿里 安全 验证")=="security_popup" && Risk("登录失效")=="offline");
        Verify(BuyerName(" 茶 沁 茗 苑 ")=="茶沁茗苑");
        Verify(BuyerName(" \r\n茶 沁 茗 苑\n您好请问在吗")=="茶沁茗苑");
        Verify(BuyerName(" A B 茶　沁 9 ")=="A B 茶沁 9");
        Verify(BuyerName(" \r\n ")=="");
        foreach(float n in new[]{1f,1.25f,1.5f,2f}) using(var b=new Bitmap((int)(1310*n),(int)(677*n))) {
            using(var g=Graphics.FromImage(b)) {
                g.Clear(Color.White);
                Verify(!Badges(b,n).Any());
                g.ScaleTransform(n,n);
                g.FillEllipse(Brushes.Red,800,200,12,12);
                g.FillRectangle(Brushes.Red,120,250,14,14);
                g.FillRectangle(Brushes.Red,120,320,2,2);
                g.FillEllipse(Brushes.Red,90,400,38,38);
                Verify(!Badges(b,n).Any());
                g.FillEllipse(Brushes.Red,103,155,12,12); // header (109,161)
                g.FillEllipse(Brushes.Red,271,285,12,12); // timer (277,291)
                g.FillEllipse(Brushes.Red,105,278,12,12); // unread (111,284)
                g.FillRectangle(Brushes.White,110,281,2,6);
            }
            var points=Badges(b,n).ToList();
            var point=points.Single();
            Verify(Math.Abs(point.X-111*n)<=1 && Math.Abs(point.Y-284*n)<=1);
            var rows=new List<object>();
            Verify(Scan(b,n,true,(bmp,roi)=>"请拖动滑块",rows)=="slider" && rows.Count==0);
            Verify(Scan(b,n,true,(bmp,roi)=>{
                if(roi.Height!=(int)(27*n)) return "";
                Verify(roi.Right==(int)(245*n) && roi.Top==point.Y-(int)(12*n)
                    && roi.Left==point.X+(int)(7*n));
                return "茶 沁 茗 苑\n您好请问在吗";
            },rows)==null);
            Verify(rows.Single().Equals(new {x=point.X,y=point.Y,buyer="茶沁茗苑"}));
        }
        // Verify ROI boundary clamping when the window is narrower than 245*scale.
        using(var edge=new Bitmap(240,260)) {
            using(var g=Graphics.FromImage(edge)) {
                g.Clear(Color.White);
                g.FillEllipse(Brushes.Red,105,222,12,12);
            }
            var edgeRows=new List<object>();
            Verify(Scan(edge,1.0,true,(bmp,roi)=>roi.Y==43?"":
                (roi.Left>=0 && roi.Top>=0 && roi.Right==edge.Width && roi.Bottom<=edge.Height?"茶沁茗苑":""),
                edgeRows)==null);
            Verify(edgeRows.Single().Equals(new {x=111,y=228,buyer="茶沁茗苑"}));
        }
        bool called=false;
        Verify(ForegroundInput.Dispatch(true,()=>called=true)==@"Local\PolarisB_ForegroundInputLock"
            && !called);

        // Stage 1: v0.36.1 tiled negative left tolerance (-64 * DPI/96), WorkingArea.Right,
        // visible intersection clipping, UIA chatNick parser, freshness, color/icon checks, HostLease.
        var tiled=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",
            title="肆计包装:北极星-接待中心",scale=1,
            rect=new Rect {left=-30,top=672,right=1280,bottom=1400}};
        Verify(tiled.Reception(2560,1440));
        Verify(Layout(new List<Rect>{tiled.rect},new List<Rect>{new Rect{left=1280,top=0,right=2560,bottom=1400}})=="separate");
        Verify(Layout(new List<Rect>{tiled.rect},new List<Rect>{new Rect{left=1279,top=0,right=2560,bottom=1400}})=="overlap");
        foreach(double s in new[]{1.0,1.25,1.5,2.0}) {
            int sw=(int)(2560*s),sh=(int)(1440*s);
            int lim=(int)(64*s);
            var okWin=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",
                title="肆计包装:北极星-接待中心",scale=s,
                rect=new Rect {left=-lim,top=(int)(672*s),right=(int)(1246*s),bottom=(int)(1400*s)}};
            Verify(okWin.Reception(sw,sh));
            okWin.rect.left=-lim-1;
            Verify(!okWin.Reception(sw,sh));
        }
        var workArea=new Rectangle(0,0,2560,1400);
        Verify(Visible(tiled.rect,workArea)==new Rectangle(0,672,1280,728));
        using(var clipBmp=new Bitmap(1310,728)) {
            using(var g=Graphics.FromImage(clipBmp)) g.Clear(Color.Black);
            Clip(clipBmp,tiled.rect,workArea);
            Verify(clipBmp.GetPixel(0,100).ToArgb()==Color.White.ToArgb());
            Verify(clipBmp.GetPixel(29,100).ToArgb()==Color.White.ToArgb());
            Verify(clipBmp.GetPixel(30,100).ToArgb()==Color.Black.ToArgb());
            Verify(clipBmp.GetPixel(1309,727).ToArgb()==Color.Black.ToArgb());
        }
        Verify(ChatNick("https://im.taobao.com/?a=1&chatNick=cntaobao%E8%8C%B6%E6%B2%81%E8%8C%97%E8%8B%91&b=2")=="茶沁茗苑");
        Verify(ChatNick("https://im.taobao.com/?chatNick=cntaobaoTestBuyer")=="TestBuyer");
        Verify(ChatNick("https://im.taobao.com/?chatNick=otherprefix")=="");
        Verify(ChatNick("https://im.taobao.com/?chatNick=cntaobaoA&chatNick=cntaobaoB")=="");
        Verify(ChatNick("not-a-url")=="");
        var nowTime=DateTime.Today.AddHours(14).AddMinutes(30).AddSeconds(45);
        Verify(Fresh("14:30",nowTime));
        Verify(Fresh("14:30:00",nowTime));
        Verify(Fresh("14:29:00",nowTime));
        Verify(!Fresh("14:28:00",nowTime));
        Verify(!Fresh("14:31:00",nowTime));
        Verify(!Fresh("昨天14:30",nowTime));
        using(var iconBmp=new Bitmap(120,60)) {
            using(var g=Graphics.FromImage(iconBmp)) {
                g.Clear(Color.White);
                g.FillEllipse(new SolidBrush(Color.FromArgb(24,144,255)),10,10,10,10);
                g.FillEllipse(new SolidBrush(Color.FromArgb(220,40,40)),40,10,10,10);
            }
            Verify(ColorMark(iconBmp,new Rectangle(5,5,20,20),true));
            Verify(!ColorMark(iconBmp,new Rectangle(5,5,20,20),false));
            Verify(ColorMark(iconBmp,new Rectangle(35,5,20,20),false));
            Verify(!ColorMark(iconBmp,new Rectangle(35,5,20,20),true));
            Verify(!ColorMark(iconBmp,new Rectangle(70,5,20,20),true));
            Verify(!ColorMark(iconBmp,new Rectangle(70,5,20,20),false));
        }
        using(var trBmp=new Bitmap(60,60)) {
            using(var g=Graphics.FromImage(trBmp)) {
                g.Clear(Color.White);
                Verify(!TransferIcon(trBmp,new Point(30,30)));
                using(var pen=new Pen(Color.FromArgb(60,60,60),2f)) {
                    g.DrawEllipse(pen,21,21,18,18);
                    g.DrawLine(pen,26,30,34,30);
                    g.DrawLine(pen,31,27,34,30);
                    g.DrawLine(pen,31,33,34,30);
                }
            }
            Verify(TransferIcon(trBmp,new Point(30,30)));
        }
        string leaseName=@"Local\PolarisTestLease-"+Guid.NewGuid().ToString("N");
        bool leaseBlocked=false;
        Verify(HostLease.Try(leaseName,()=>{
            var t=new System.Threading.Thread(()=>{ leaseBlocked=!HostLease.Try(leaseName,()=>{}); });
            t.Start(); t.Join();
        }));
        Verify(leaseBlocked);
        Verify(HostLease.Try(leaseName,()=>{}));
        string prevEnv=Environment.GetEnvironmentVariable("POLARIS_RECEPTION_LEASE");
        try {
            Environment.SetEnvironmentVariable("POLARIS_RECEPTION_LEASE",null);
            Verify(!HostLease.Armed());
            string sigName=@"Local\PolarisTestSig-"+Guid.NewGuid().ToString("N");
            Environment.SetEnvironmentVariable("POLARIS_RECEPTION_LEASE",sigName);
            Verify(!HostLease.Armed());
            using(var ev=new System.Threading.EventWaitHandle(false,System.Threading.EventResetMode.ManualReset,sigName)) {
                Verify(!HostLease.Armed());
                ev.Set();
                Verify(HostLease.Armed());
                ev.Reset();
                Verify(!HostLease.Armed());
            }
        } finally {
            Environment.SetEnvironmentVariable("POLARIS_RECEPTION_LEASE",prevEnv);
        }
        Console.WriteLine("Windows, badge ROI, DPI, popup priority and dry mutex passed");
    }
}
