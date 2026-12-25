using System;
using System.Collections.Generic;

internal static partial class Probe {
    static Window Synthetic(double scale,int x,int y,int width,int height,string title) {
        return new Window {process="AliWorkbench",cls="Qt5152QWindowToolSaveBits",
            title=title,scale=scale,rect=new Rect {left=(int)(x*scale),top=(int)(y*scale),
            right=(int)((x+width)*scale),bottom=(int)((y+height)*scale)}};
    }
    static void PopupTests() {
        foreach(double dpi in new[]{1,1.25,1.5,1.75,2}) {
            int width=(int)(2560*dpi),height=(int)(1440*dpi);
            var bar=Synthetic(dpi,2190,10,370,127,"");
            var notice=Synthetic(dpi,1050,580,460,280,"");
            notice.body="消息 通知 新订单";
            var toast=Synthetic(dpi,2200,1250,350,110,"1个账号·1个联系人 超时123秒");
            toast.process="AliRender";
            Verify(MatchPopup(bar,width,height)=="floating_bar");
            Verify(MatchPopup(notice,width,height)=="center_notice");
            Verify(MatchPopup(toast,width,height)=="corner_toast");
            var windows=new List<Window>{bar,notice,toast};
            string risk=null;
            int calls=0;
            Func<Window,bool> fake=w=>{calls++;return true;};
            string log=Json.Serialize(Guard(windows,width,height,false,ref risk,fake));
            Verify(calls==0 && !log.Contains("123秒") && !log.Contains("新订单"));
            foreach(string field in new[]{"would_clean","window_class","title_category","rect",
                "left","right","top","bottom","reason","popup_type","floating_bar","corner_toast","center_notice"})
                Verify(log.Contains(field));
            Verify(Json.Serialize(Guard(windows,width,height,true,ref risk,fake)).Contains("cleaned") && calls==3);
            Verify(Json.Serialize(Guard(windows,width,height,true,ref risk,w=>false)).Contains("stale_or_hide_failed"));
            calls=0;
            Verify(!SameContent(toast,"超时123秒"));
            Verify(SameContent(toast,"超时 124 秒"));
            toast.body="";
            Guard(windows,width,height,true,ref risk,w=>{
                calls++;
                return SameContent(w,"安全验证");
            });
            Verify(risk=="security_popup" && calls==1);
            bar.body="";
            calls=0;
            foreach(string text in new[]{"滑 块","安全验证","登录失效","验证码","请重新登录"}) {
                toast.body=text;
                risk=null;
                Verify(MatchPopup(toast,width,height)==null);
                Verify(Json.Serialize(Guard(windows,width,height,true,ref risk,fake)).Contains("skipped_protected"));
                Verify(calls==0 && risk!=null);
            }
            toast.body="";
            foreach(string name in new[]{"Reception","千牛客服接待","千牛工作台","WeWorkWindow","WXWork","Polaris","北极星"}) {
                toast.title=name+" 超时";
                Verify(MatchPopup(toast,width,height)==null);
                toast.title="超时";
                toast.cls=name;
                Verify(MatchPopup(toast,width,height)==null);
            }
            foreach(string process in new[]{"WXWork","Polaris","AliIM","AliWorkbenchHelper"}) {
                bar.process=process;
                Verify(MatchPopup(bar,width,height)==null);
            }
            notice.body="";
            Verify(MatchPopup(notice,width,height)==null);
            Verify(MatchPopup(Synthetic(dpi,0,0,370,127,"超时"),width,height)==null);
            Verify(MatchPopup(Synthetic(dpi,700,300,1160,840,"消息通知"),width,height)==null);
            Verify(MatchPopup(Synthetic(dpi,2200,1250,350,110,""),width,height)==null);
        }

        // B-station 2560x1440 @ 96 DPI real-world popup & main-window protection regression.
        const int bw=2560,bh=1440;
        var bReception=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=16,top=687,right=1326,bottom=1364},body="消息通知 新订单"};
        var bWorkbench=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="千牛工作台",scale=1,
            rect=new Rect {left=17,top=6,right=1336,bottom=686},body="消息通知"};
        var bWorkbenchUntitle=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=17,top=6,right=1336,bottom=686},body="消息通知"};
        var bWecom=new Window {process="WXWork",cls="WeWorkWindow",title="企业微信",scale=1,
            rect=new Rect {left=1325,top=0,right=2560,bottom=1400},body="消息通知"};
        var bPolaris=new Window {process="Polaris",cls="Qt5152QWindowIcon",title="北极星",scale=1,
            rect=new Rect {left=960,top=500,right=1600,bottom=900},body="消息通知"};
        var bBar=new Window {process="AliWorkbench",cls="Qt5152QWindowToolSaveBits",title="",scale=1,
            rect=new Rect {left=1735,top=20,right=2105,bottom=147},body="客服接待数据 0"};
        var bNotice=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=960,top=500,right=1600,bottom=900},body="消息通知\n北极星客服\n新订单"};
        var bToast=new Window {process="AliWorkbench",cls="Qt5152QWindowToolSaveBits",title="",scale=1,
            rect=new Rect {left=2160,top=1280,right=2560,bottom=1400},body="1个账号·1个联系人·超时 北极星客服"};

        Verify(bReception.Reception(bw,bh));
        Verify(ShouldReadPopupBody(bBar,bReception,true));
        Verify(ShouldReadPopupBody(bNotice,bReception,true));
        Verify(ShouldReadPopupBody(bToast,bReception,true));
        Verify(!ShouldReadPopupBody(bReception,bReception,true));
        Verify(!ShouldReadPopupBody(bWorkbench,bReception,true));

        Verify(MatchPopup(bBar,bw,bh)=="floating_bar");
        Verify(MatchPopup(bNotice,bw,bh)=="center_notice");
        Verify(MatchPopup(bToast,bw,bh)=="corner_toast");

        // Protected windows must never match or be hidden.
        Verify(MatchPopup(bReception,bw,bh)==null);
        Verify(MatchPopup(bWorkbench,bw,bh)==null);
        Verify(MatchPopup(bWorkbenchUntitle,bw,bh)==null);
        Verify(MatchPopup(bWecom,bw,bh)==null);
        Verify(MatchPopup(bPolaris,bw,bh)==null);
        var bIconNoKeyword=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=960,top=500,right=1600,bottom=900},body="普通窗口"};
        Verify(MatchPopup(bIconNoKeyword,bw,bh)==null);
        var bIconCorner=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=2160,top=1280,right=2560,bottom=1400},body="1个账号·1个联系人·超时"};
        Verify(MatchPopup(bIconCorner,bw,bh)==null);
        var bNoticeSlider=new Window {process="AliWorkbench",cls="Qt5152QWindowIcon",title="",scale=1,
            rect=new Rect {left=960,top=500,right=1600,bottom=900},body="消息通知 请向右滑动安全验证"};
        Verify(MatchPopup(bNoticeSlider,bw,bh)==null && PopupRisk(bNoticeSlider)!=null);

        // Guard hides only the 3 popups and never touches Reception/Workbench; overlap drops after hiding.
        var bFrame=new List<Window>{bReception,bWorkbench,bBar,bNotice,bToast};
        var hidden=new HashSet<Window>();
        string bRisk=null;
        string bLog=Json.Serialize(Guard(bFrame,bw,bh,true,ref bRisk,w=>{hidden.Add(w);return true;}));
        Verify(bRisk==null && hidden.Count==3 && hidden.Contains(bBar) && hidden.Contains(bNotice) && hidden.Contains(bToast));
        Verify(!hidden.Contains(bReception) && !hidden.Contains(bWorkbench));
        Verify(bLog.Contains("floating_bar") && bLog.Contains("center_notice") && bLog.Contains("corner_toast"));
        var wecomRects=new List<Rect>{new Rect {left=1340,top=0,right=2560,bottom=1400}};
        Verify(AnyOverlap(bFrame,wecomRects));
        Verify(!AnyOverlap(bFrame.FindAll(w=>!hidden.Contains(w)),wecomRects));
        Console.WriteLine("Popup guard tests passed");
    }
}
