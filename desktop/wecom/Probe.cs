using System;
using System.Linq;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.WindowsRuntime;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;

sealed class Tuning {
 public int grayLow=213,grayHigh=241, limit=0;
 public int mode=3, scale=3, divider=0, margin=0, header=0, headerRight=0, headerHeight=0, headerScale=2, headerY=0;
}
sealed class Probe {
 public string State="start";
 public int Left,Top,Bottom,Headers,Lines,TitleY,Split,Level,Prefix,TestLines;
 public int[][] HeaderBounds;
 public int Right,Boxes;
 public string[] Labels=new string[0];
 public bool Verified;
 class Line {public string Text;public int X,Y,End;}
 static List<Line> Scan(Bitmap b,Rectangle rect,int factor) {
    var engine=OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language("zh-Hans-CN"));
    if(engine==null)throw new InvalidOperationException("language");
    int zoom=(int)Math.Min(factor,OcrEngine.MaxImageDimension/Math.Max(rect.Width,rect.Height));
    if(zoom<1||rect.Width<5||rect.Height<5)throw new InvalidOperationException("area");
    using(var image=new Bitmap(rect.Width*zoom,rect.Height*zoom,PixelFormat.Format32bppArgb)){
        using(var g=Graphics.FromImage(image)){
            g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
            g.DrawImage(b,new Rectangle(0,0,image.Width,image.Height),rect,GraphicsUnit.Pixel);
        }
        var data=image.LockBits(new Rectangle(0,0,image.Width,image.Height),ImageLockMode.ReadOnly,image.PixelFormat);
        var bytes=new byte[data.Stride*image.Height];
        try{Marshal.Copy(data.Scan0,bytes,0,bytes.Length);}finally{image.UnlockBits(data);}
        // GDI clients can leave alpha zero.
        for(int i=3;i<bytes.Length;i+=4)bytes[i]=255;
        using(var software=SoftwareBitmap.CreateCopyFromBuffer(bytes.AsBuffer(),BitmapPixelFormat.Bgra8,image.Width,image.Height,BitmapAlphaMode.Ignore)){
            var result=engine.RecognizeAsync(software).AsTask().GetAwaiter().GetResult();
            return result.Lines.Where(l=>l.Words.Count>0).Select(l=>new Line {
                Text=l.Text.Trim(), X=rect.X+(int)(l.Words.Min(w=>w.BoundingRect.X)/zoom),
                Y=rect.Y+(int)(l.Words.Min(w=>w.BoundingRect.Y)/zoom),
                End=rect.Y+(int)(l.Words.Max(w=>w.BoundingRect.Bottom)/zoom)
            }).OrderBy(x=>x.Y).ThenBy(x=>x.X).ToList();
        }
    }
 }
 // Find a horizontal boundary spanning the conversation pane. Never scan below it.
 static int Edge(Bitmap b,int x0,int from,int to,bool last,int x1){
    int best=0, strength=0;
    for(int y=from;y<to && y<b.Height-3;y++){
        int changed=0,points=0;
        for(int x=x0;x<x1-15;x+=23){
            int c=b.GetPixel(x,y).G;
            int delta=Math.Max(Math.Abs(c-b.GetPixel(x,y-2).G),Math.Abs(c-b.GetPixel(x,y+2).G));
            if(delta>=5) changed++;
            points++;
        }
        if(changed>points*0.77 && (best==0||changed>strength||last&&changed==strength)){
           best=y;strength=changed;
        }
    }
    return best;
 }
 public string[] Read(Bitmap b,double dpi,Tuning t){
    Verified=false;
    int width=b.Width,height=b.Height;
    State="title"; Top=Bottom=Left=TitleY=Split=Lines=Headers=Level=0;
    if(width<390||height<320){State="small";return new string[0];}
    int h=Math.Min((int)(80*dpi),height/4);
    int start=Math.Min((int)(154*dpi),width/3);
    if(t.header>0 && t.header<width-250)start=t.header;
    if(t.headerHeight>=20&&t.headerHeight<height/4)h=t.headerHeight;
    int end=t.headerRight>start+40&&t.headerRight<width?t.headerRight:width;
    int y=t.headerY>=0&&t.headerY<h-10?t.headerY:0;
    var header=Scan(b,new Rectangle(start,y,end-start,h-y),t.headerScale>0&&t.headerScale<4?t.headerScale:t.scale);
    HeaderBounds=header.Take(5).Select(l=>new int[]{l.X,l.Y,l.End}).ToArray();
    Prefix=header.Count(l=>Guard.Tight(l.Text).StartsWith(Guard.Group,StringComparison.Ordinal));
    Headers=header.Count;
    var titles=header.Where(l=>Guard.Title(l.Text)&&l.Y<=61*dpi).ToList();
    if(titles.Count!=1){State=header.Count==0?"blank":"title";return new string[0];}
    var title=titles[0];TitleY=title.Y;
    Left=title.X;
    if(Left<start||width-Left<230){State="layout";return new string[0];}
    Right=width-(int)(152*dpi);
    for(int x=width-(int)(85*dpi);x>=Math.Max(Left+235,width-(int)(275*dpi));x--){
        int contrast=0,total=0;
        for(int j=h+8;j<height-8;j+=17){
            int c=b.GetPixel(x,j).G;
            if(c+6<=b.GetPixel(x-2,j).G&&c+6<=b.GetPixel(x+2,j).G)contrast++;
            total++;
        }
        if(contrast>total*.65){Right=x;break;}
    }
    if(t.limit>Left+160 && t.limit<Right)Right=t.limit;
    if(Right-Left<160){State="layout";return new string[0];}
    Top=Edge(b,Left,title.End+2,Math.Min(title.End+(int)(48*dpi),height/3),false,Right);
    if(Top==0)Top=title.End+(int)(23*dpi);
    Top+=3;
    Split=Edge(b,Left,Math.Max(Top+45,height/3),height-(int)(60*dpi),true,Right);
    Bottom=Split-3;
    if(t.divider>0 && t.divider<=height-60)Bottom=t.divider;
    if(Bottom<=Top+35 || Bottom>height-60){State="divider";return new string[0];}
    Verified=true;
    int offset=t.margin>0&&t.margin<200?t.margin:0;
    var chat=new Rectangle(Left+offset,Top,Right-Left-offset-4,Bottom-Top);
    var blocks=Bubbles.Extract(b,chat,dpi,t.grayLow,t.grayHigh);
    Boxes=blocks.Count;
    var items=new List<string>();
    var labels=new List<string>();
    foreach(var block in blocks){
        var text=String.Join(" ",Scan(b,block.Area,t.scale).Select(l=>l.Text));
        if(text.Length==0 || text.Length>500)continue;
        items.Add(text);
        string who=block.Own?"右侧":"左侧";
        int above=(int)(22*dpi);
        if(!block.Own && block.Area.Top-Top>=above){
            var nick=new Rectangle(chat.Left,block.Area.Top-above,Math.Min(chat.Width,(int)(326*dpi)),above);
            var names=Scan(b,nick,2);
            if(names.Count==1 && names[0].X<=chat.Left+15*dpi && names[0].Text.Length<65)who+=" · "+names[0].Text;
        }
        labels.Add(who);
    }
    Labels=labels.ToArray();
    var lines=items.ToArray();
    Lines=lines.Length;
    TestLines=lines.Count(l=>Guard.Tight(l).Contains("北极星只读测试"));
    State="matched";
    return lines;
 }
}
