using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;

internal static partial class Probe {
    static void OcrSmoke() {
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
                if(roi.Height!=24*n) return "";
                Verify(roi.Right==(int)(245*n) && roi.Top==point.Y-(int)(9*n));
                return "茶 沁 茗 苑\n您好请问在吗";
            },rows)==null);
            Verify(rows.Single().Equals(new {x=point.X,y=point.Y,buyer="茶沁茗苑"}));
        }
        bool called=false;
        Verify(ForegroundInput.Dispatch(true,()=>called=true)==@"Local\PolarisB_ForegroundInputLock"
            && !called);
        Console.WriteLine("Windows, badge ROI, DPI, popup priority and dry mutex passed");
    }
}
