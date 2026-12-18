// C# port of wxbot/detector/bubble.py from zhu-tingshuai/personal_wxwork_ZTS,
// revision 27e83109761c, Copyright (c) 2026 zhu-tingshuai. MIT, see LICENSE-wxwork.txt.
// Adaptation: WXWork 5.0 light theme, keep both sides, omit unbacked text rows,
// constrain the crop to each bubble and preserve chronological order.
using System;
using System.Linq;
using System.Drawing;
using System.Collections.Generic;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

static class Bubbles {
 public static bool Blue(int r,int g,int b,int excess=15,int min=200){
    return b>r+excess && b>=g && b>=min;
 }
 public static bool Gray(int r,int g,int b,int low=230,int high=254,int diff=10){
    return r>=low&&r<=high&&g>=low&&g<=high&&b>=low&&b<=high&&
      Math.Max(Math.Abs(r-g),Math.Max(Math.Abs(r-b),Math.Abs(g-b)))<diff;
 }
 public sealed class Block {
    public Rectangle Area;
    public bool Own;
 }
 public static List<Block> Extract(Bitmap bitmap,Rectangle chat,double dpi,int lo,int hi){
    var result=new List<Block>();
    int w=chat.Width,h=chat.Height;
    if(w<40||h<40)return result;
    var data=bitmap.LockBits(chat,ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
    var pixels=new byte[w*h*4];
    try{for(int y=0;y<h;y++)Marshal.Copy(IntPtr.Add(data.Scan0,y*data.Stride),pixels,4*y*w,4*w);}
    finally{bitmap.UnlockBits(data);}
    var side=new int[h];var left=new int[h];var right=new int[h];
    int threshold=Math.Min((int)(w*.15),(int)(22*dpi));
    for(int y=0;y<h;y++){
        int gray=0,blue=0,gl=w,gr=0,bl=w,br=0;
        for(int x=0;x<w;x++){
            int k=(y*w+x)*4,b=pixels[k],g=pixels[k+1],r=pixels[k+2];
            if(Blue(r,g,b)){blue++;bl=Math.Min(x,bl);br=x;}
            else if(Gray(r,g,b,lo,hi,14)){gray++;gl=Math.Min(x,gl);gr=x;}
        }
        if(blue>=threshold&&br>=w*.85&&bl>w*.06){side[y]=2;left[y]=bl;right[y]=br;}
        else if(gray>=threshold&&gl<w*.15&&gr-gl<w*.94){side[y]=1;left[y]=gl;right[y]=gr;}
    }
    // Upstream's bottom-to-top scan, merging short interruptions in a band.
    for(int y=h-1;y>=0;){
        if(side[y]==0){y--;continue;}
        int bot=y,kind=side[y],top=y,x0=w,x1=0;
        while(y>=0 && top-y<=8){
            if(side[y]!=0&&side[y]!=kind)break;
            if(side[y]==kind){top=y;x0=Math.Min(x0,left[y]);x1=Math.Max(x1,right[y]);}
            y--;
        }
        if(bot-top<15*dpi||bot-top>h*.80||top<1||bot>=h-1||x1-x0<20*dpi)continue;
        result.Add(new Block{Own=kind==2,Area=new Rectangle(chat.X+x0,chat.Y+top,x1-x0+1,bot-top+1)});
        if(result.Count>=28)break;
    }
    result.Reverse();
    return result;
 }
}
