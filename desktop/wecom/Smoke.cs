using System;
using System.Drawing;
using System.Linq;
using System.Drawing.Imaging;
class Smoke {
 public static void Run(){
    // MIT, adapted from personal_wxwork_ZTS/tests/test_detector/test_bubble.py
    if(!Bubbles.Blue(100,200,220)||Bubbles.Blue(200,200,200)||Bubbles.Blue(255,50,50)
      ||!Bubbles.Gray(240,238,242)||Bubbles.Gray(100,200,50)||Bubbles.Gray(50,50,50)
      ||Bubbles.Blue(180,180,195)||!Bubbles.Blue(180,180,195,10,190))throw new Exception("pixel rules");
    using(var b=new Bitmap(1100,760,PixelFormat.Format32bppArgb))
    using(var g=Graphics.FromImage(b))
    using(var f=new Font("Microsoft YaHei UI",16F,FontStyle.Regular,GraphicsUnit.Pixel)) {
        g.Clear(Color.White);
        g.DrawString("北极星测试群 (3)",f,Brushes.Black,312,22);
        g.DrawLine(Pens.LightGray,290,64,1099,64);
        g.FillRectangle(Brushes.Gainsboro,312,432,180,36);
        g.DrawString("北极星只读测试01",f,Brushes.Black,322,440);
        g.DrawString("测试成员",f,Brushes.DimGray,312,406);
        g.DrawString("20:30",f,Brushes.DimGray,600,262);
        g.DrawString("修改群名",f,Brushes.DimGray,600,311);
        g.DrawLine(Pens.LightGray,945,65,945,759);
        g.DrawString("右边成员",f,Brushes.Black,970,420);
        g.DrawLine(Pens.LightGray,290,580,1099,580);
        g.DrawString("不能读取输入草稿",f,Brushes.Black,390,650);
        g.DrawString("不能读取侧栏",f,Brushes.Black,98,330);
        var s=new Probe();
        var a=s.Read(b,1.0,new Tuning());
        Console.WriteLine(s.State+" "+s.Top+" "+s.Bottom+" "+String.Join("|",a));
        if(a.Length!=1||Guard.Test(a[0])!=1)throw new Exception("OCR scope");
        g.FillRectangle(Brushes.White,300,0,600,61);
        g.DrawString("北极星测试群2",f,Brushes.Black,312,22);
        if(s.Read(b,1.0,new Tuning()).Length!=0)throw new Exception("different chat");
        g.Clear(Color.FromArgb(244,246,249));
        using(var title=new Font("Microsoft YaHei UI",17F,FontStyle.Bold,GraphicsUnit.Pixel))
        using(var body=new Font("Microsoft YaHei UI",13F,FontStyle.Regular,GraphicsUnit.Pixel))
        using(var fill=new SolidBrush(Color.FromArgb(228,231,235))){
          g.DrawString("北极星测试群",title,Brushes.Black,324,26);
          g.DrawLine(Pens.Gainsboro,310,80,1099,80);
          g.DrawLine(Pens.Gainsboro,920,80,920,759);
          g.FillRectangle(Brushes.White,326,552,578,190);
          g.DrawRectangle(Pens.Gainsboro,326,552,578,190);
          g.DrawString("群聊草稿",f,Brushes.Black,339,608);
          g.DrawString("成员名称",f,Brushes.Black,931,180);
          g.DrawString("时间提示",f,Brushes.Gray,588,126);
          g.FillRectangle(fill,326,256,128,34);
          g.DrawString("北极星只读测试01",body,Brushes.Black,334,263);
          g.FillRectangle(fill,326,356,128,34);
          g.DrawString("北极星只读测试02",body,Brushes.Black,334,363);
          var v=s.Read(b,1.0,new Tuning());
          Console.WriteLine(s.State+" "+s.Top+" "+s.Bottom+" "+String.Join("|",v));
          if(v.Length!=2||Guard.Test(v[0])!=1||Guard.Test(v[1])!=2)throw new Exception("two bubbles");
        }
    }
 }
 static int Main(){try{Run();return 0;}catch(Exception e){Console.WriteLine(e.ToString());return 1;}}
}
