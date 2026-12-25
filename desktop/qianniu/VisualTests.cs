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
        Console.WriteLine("Windows, badge ROI, DPI, popup priority and dry mutex passed");
    }
}
