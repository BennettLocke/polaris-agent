using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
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

    static byte[] CopyBgra(Bitmap image, out int stride) {
        var data=image.LockBits(new Rectangle(Point.Empty,image.Size),
            ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
        stride=data.Stride;
        var bytes=new byte[stride*image.Height];
        try { Marshal.Copy(data.Scan0,bytes,0,bytes.Length); }
        finally { image.UnlockBits(data); }
        return bytes;
    }

    static string Recognize(OcrEngine engine, byte[] bytes, int width, int height) {
        using(var software=SoftwareBitmap.CreateCopyFromBuffer(bytes.AsBuffer(),
            BitmapPixelFormat.Bgra8,width,height,BitmapAlphaMode.Ignore)) {
            var result=engine.RecognizeAsync(software).AsTask().GetAwaiter().GetResult();
            return String.Join("\n",result.Lines.Select(l=>l.Text.Trim())).Trim();
        }
    }

    static string ReadRegion(Bitmap source, Rectangle region) {
        return ReadRegion(source,region,false);
    }

    static string ReadRegion(Bitmap source, Rectangle region, bool nickname) {
        var engine=OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language("zh-Hans-CN"));
        if(engine==null) throw new InvalidOperationException("OCR language");
        // PrintWindow can leave alpha zero. Copy RGB before resizing.
        using(var rgb=source.Clone(region,PixelFormat.Format24bppRgb)) {
            if(!nickname) {
                int zoom=(int)Math.Min(3,OcrEngine.MaxImageDimension/Math.Max(region.Width,region.Height));
                if(zoom<1) throw new InvalidOperationException("ROI");
                using(var image=new Bitmap(rgb,region.Width*zoom,region.Height*zoom)) {
                    int stride;
                    return Recognize(engine,CopyBgra(image,out stride),image.Width,image.Height);
                }
            }
            int rw=rgb.Width,rh=rgb.Height,pad=20;
            double scale=Math.Max(1.0,Math.Min(4.0,81.0/rh));
            double limit=(double)(OcrEngine.MaxImageDimension-pad*2)/Math.Max(rw,rh);
            scale=Math.Min(scale,limit);
            if(scale<1.0) {
                pad=0;
                scale=Math.Min(3.0,(double)OcrEngine.MaxImageDimension/Math.Max(rw,rh));
            }
            if(scale<1.0) throw new InvalidOperationException("ROI");
            int srcStride;
            var srcBytes=CopyBgra(rgb,out srcStride);
            int lo=255,hi=0;
            var hist=new int[256];
            for(int y=0;y<rh;y++) for(int x=0;x<rw;x++) {
                int i=y*srcStride+x*4;
                int v=(29*srcBytes[i]+150*srcBytes[i+1]+77*srcBytes[i+2])>>8;
                if(v<lo) lo=v;
                if(v>hi) hi=v;
                hist[v]++;
            }
            int bg=hi,acc=0,tot=rw*rh;
            for(int i=255;i>=0;i--) {
                acc+=hist[i];
                if(acc>=Math.Max(1,tot/10)) { bg=i; break; }
            }
            int range=bg-lo;
            int sw=Math.Max(1,(int)Math.Round(rw*scale)),sh=Math.Max(1,(int)Math.Round(rh*scale));
            int w=sw+pad*2,h=sh+pad*2;
            using(var image=new Bitmap(w,h,PixelFormat.Format32bppArgb)) {
                using(var g=Graphics.FromImage(image))
                using(var attrs=new ImageAttributes()) {
                    g.Clear(Color.FromArgb(bg,bg,bg));
                    g.InterpolationMode=InterpolationMode.HighQualityBicubic;
                    g.PixelOffsetMode=PixelOffsetMode.Half;
                    attrs.SetWrapMode(WrapMode.TileFlipXY);
                    g.DrawImage(rgb,new Rectangle(pad,pad,sw,sh),0,0,rw,rh,GraphicsUnit.Pixel,attrs);
                }
                int stride;
                var bytes=CopyBgra(image,out stride);
                var gray=new byte[w*h];
                for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
                    int i=y*stride+x*4;
                    int v=(29*bytes[i]+150*bytes[i+1]+77*bytes[i+2])>>8;
                    if(range>=24) v=Math.Max(0,Math.Min(255,(v-lo)*255/range));
                    gray[y*w+x]=(byte)v;
                }
                var sharp=(byte[])gray.Clone();
                for(int y=1;y<h-1;y++) for(int x=1;x<w-1;x++) {
                    int k=y*w+x;
                    int blur=(gray[k-w-1]+2*gray[k-w]+gray[k-w+1]
                        +2*gray[k-1]+4*gray[k]+2*gray[k+1]
                        +gray[k+w-1]+2*gray[k+w]+gray[k+w+1])>>4;
                    int v=(int)Math.Round(gray[k]+0.35*(gray[k]-blur));
                    sharp[k]=(byte)Math.Max(0,Math.Min(255,v));
                }
                for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
                    int i=y*stride+x*4;
                    byte v=sharp[y*w+x];
                    bytes[i]=bytes[i+1]=bytes[i+2]=v;
                    bytes[i+3]=255;
                }
                return Recognize(engine,bytes,w,h);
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
                       Func<Bitmap,Rectangle,string> read,List<object> rows,
                       Func<Bitmap,Rectangle,string> readBuyer=null) {
        int w=image.Width,h=image.Height;
        var risk=Risk(read(image,new Rectangle(w/5,h/6,3*w/5,2*h/3)));
        if(risk!=null || !reception) return risk;
        foreach(var p in Badges(image,scale)) {
            // Nickname beside the avatar, before the wait timer.
            int start=Math.Max(0,p.X+(int)(7*scale));
            int top=Math.Max(0,p.Y-(int)(12*scale));
            int end=Math.Min((int)(245*scale),w);
            int bottom=Math.Min(h,top+(int)(27*scale));
            if(end-start<40*scale || bottom<=top || rows.Count>=16) throw new InvalidOperationException("ROI");
            var box=Rectangle.FromLTRB(start,top,end,bottom);
            rows.Add(new {x=p.X,y=p.Y,buyer=BuyerName((readBuyer ?? read)(image,box))});
        }
        return null;
    }
}
