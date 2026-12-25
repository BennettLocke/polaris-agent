using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.RegularExpressions;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;

internal static partial class Probe {
    // Scale physical pixels to logical UI units, not to the full monitor width.
    internal static IEnumerable<Point> Badges(Bitmap image, double scale) {
        int left=(int)(75*scale), top=(int)(220*scale);
        int width=Math.Min(image.Width,(int)(135*scale)+1)-left;
        int height=image.Height-top-(int)(25*scale);
        if (width<=0 || height<=0) yield break;
        var mask=new bool[width,height];
        for(int y=0;y<height;y++) for(int x=0;x<width;x++) {
            var c=image.GetPixel(left+x,top+y);
            mask[x,y]=c.R>=190 && c.R-c.G>=95 && c.R-c.B>=75;
        }
        var pending=new Queue<Point>();
        for(int y=0;y<height;y++) for(int x=0;x<width;x++) {
            if (!mask[x,y]) continue;
            int min=x,max=x,bottom=y,count=0;
            mask[x,y]=false;
            pending.Enqueue(new Point(x,y));
            while(pending.Count>0) {
                var p=pending.Dequeue();
                min=Math.Min(p.X,min); max=Math.Max(p.X,max);
                bottom=Math.Max(bottom,p.Y); count++;
                for(int j=Math.Max(0,p.Y-1);j<=Math.Min(height-1,p.Y+1);j++)
                    for(int i=Math.Max(0,p.X-1);i<=Math.Min(width-1,p.X+1);i++)
                        if(mask[i,j]) {
                            mask[i,j]=false;
                            pending.Enqueue(new Point(i,j));
                        }
            }
            int w=max-min+1,h=bottom-y+1;
            double fill=(double)count/(w*h);
            if(min==0 || max==width-1 || y==0 || bottom==height-1 ||
                h<5*scale || h>22*scale || w<5*scale || w>36*scale ||
                w<0.75*h || w>2.4*h || fill<0.42 || fill>0.96) continue;
            yield return new Point(left+min+w/2,top+y+h/2);
        }
    }

    static string ReadRegion(Bitmap source, Rectangle region) {
        var engine=OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language("zh-Hans-CN"));
        if(engine==null) throw new InvalidOperationException("OCR language");
        int zoom=(int)Math.Min(3,OcrEngine.MaxImageDimension/Math.Max(region.Width,region.Height));
        if(zoom<1) throw new InvalidOperationException("ROI");
        // PrintWindow can leave alpha zero. Copy RGB before resizing.
        using(var rgb=source.Clone(region,System.Drawing.Imaging.PixelFormat.Format24bppRgb))
        using(var image=new Bitmap(rgb,region.Width*zoom,region.Height*zoom)) {
            var data=image.LockBits(new Rectangle(Point.Empty,image.Size),
                System.Drawing.Imaging.ImageLockMode.ReadOnly,
                System.Drawing.Imaging.PixelFormat.Format32bppArgb);
            var bytes=new byte[data.Stride*image.Height];
            try { Marshal.Copy(data.Scan0,bytes,0,bytes.Length); }
            finally { image.UnlockBits(data); }
            using(var software=SoftwareBitmap.CreateCopyFromBuffer(bytes.AsBuffer(),
                BitmapPixelFormat.Bgra8,image.Width,image.Height,BitmapAlphaMode.Ignore)) {
                var result=engine.RecognizeAsync(software).AsTask().GetAwaiter().GetResult();
                return String.Join("\n",result.Lines.Select(l=>l.Text.Trim())).Trim();
            }
        }
    }

    static string BuyerName(string text) {
        const string han=@"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]";
        foreach(string line in text.Split('\r','\n')) {
            if(String.IsNullOrWhiteSpace(line)) continue;
            return Regex.Replace(line.Trim(),@"(?<="+han+@")[ \u3000]+(?="+han+")","");
        }
        return "";
    }

    static string Risk(string text) {
        string s=String.Concat(text.Where(c=>!Char.IsWhiteSpace(c)));
        if(s.Contains("滑块") || s.Contains("拖动验证") || s.Contains("向右滑动")) return "slider";
        if(s.Contains("安全验证") || s.Contains("安全校验") || s.Contains("身份验证")
            || s.Contains("访问验证") || s.Contains("验证码")) return "security_popup";
        if(s.Contains("登录失效") || s.Contains("重新登录") || s.Contains("登录已过期")
            || s.Contains("登录过期") || s.Contains("已掉线") || s.Contains("扫码登录")
            || s.Contains("登录状态失效") || s.Contains("登录已失效")) return "offline";
        return null;
    }

    static string Scan(Bitmap image,double scale,bool reception,
                       Func<Bitmap,Rectangle,string> read,List<object> rows) {
        int w=image.Width,h=image.Height;
        var risk=Risk(read(image,new Rectangle(w/5,h/6,3*w/5,2*h/3)));
        if(risk!=null || !reception) return risk;
        foreach(var p in Badges(image,scale)) {
            // Nickname beside the avatar, before the wait timer.
            int start=p.X+(int)(10*scale);
            int end=Math.Min((int)(245*scale),w);
            if(end-start<40*scale || rows.Count>=16) throw new InvalidOperationException("ROI");
            var box=new Rectangle(start,p.Y-(int)(9*scale),end-start,(int)(24*scale));
            rows.Add(new {x=p.X,y=p.Y,buyer=BuyerName(read(image,box))});
        }
        return null;
    }
}
