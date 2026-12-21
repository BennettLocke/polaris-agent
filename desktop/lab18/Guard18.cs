using System;
using System.Drawing;

// Keep observations alive. Only navigation is gated. No keyboard contents are captured.
sealed class InputGuard {
    long until;
    uint tick;
    bool first=true;
    Point cursor;
    public string reason="initial";
    public int holds,smallMoves;
    public long Remaining(long now){return Math.Max(0,until-now);}
#if LAB22
    // Only the exact timestamp of our own four-event paste may advance the idle sample.
    public bool Pasted(uint before,uint stamp,uint after,Point start,Point end,long now){
        if(first||now<until||tick!=before||start!=cursor||end!=start||
            after!=stamp||unchecked((int)(stamp-before))<=0)return false;
        tick=after;
        return true;
    }
    public static bool TestPaste(){
        var s=new InputGuard();var p=new Point(10,10);
        s.Sample(100,p,false,true,0);
        return !s.Pasted(100,3500,3500,p,p,2999)&&!s.Pasted(100,3500,3501,p,p,3600)&&
            !s.Pasted(100,3500,3500,p,new Point(11,10),3600)&&s.Pasted(100,3500,3500,p,p,3600)&&
            s.Sample(3500,p,false,true,3601)&&!s.Sample(3602,p,false,true,3602);
    }
#endif
    public bool Sample(uint current,Point position,bool buttons,bool foreground,long now){
        bool change=first||current!=tick||position!=cursor||buttons||!foreground;
        if(change){
            bool jitter=!first&&foreground&&!buttons&&position!=cursor&&
                Math.Abs(position.X-cursor.X)<=3&&Math.Abs(position.Y-cursor.Y)<=3;
            long wait=first?3000:jitter?3500:15000;
            if(first||now>=until)holds++;
            if(jitter)smallMoves++;
            reason=first?"startup":!foreground?"foreground":buttons?"button":jitter?"small-move":position!=cursor?"pointer":unchecked((int)(current-tick))<0?"older-tick":"input-tick";
            until=Math.Max(until,now+wait);
            tick=current;cursor=position;first=false;
        }
        return foreground&&!buttons&&now>=until;
    }
    public static int Test(){
        var s=new InputGuard();var p=new Point(5,7);
        if(s.Sample(0xffffffff,p,false,false,0)||s.reason!="startup"||!s.Sample(0xffffffff,p,false,true,3001))return 11;
        p.X++;
        if(s.Sample(1,p,false,true,3010)||s.Sample(1,p,false,true,6200)||!s.Sample(1,p,false,true,6700))return 12;
        if(s.Sample(2,p,false,true,6800)||s.Sample(2,p,false,true,21799)||!s.Sample(2,p,false,true,21800))return 13;
        if(s.Sample(2,p,true,true,23000)||s.Sample(2,p,false,false,38000))return 14;
        p.X++;
        if(s.Sample(3,p,false,true,41000)||s.Sample(3,p,false,true,52999))return 15;
        if(!s.Sample(3,p,false,true,53001))return 16;
        if(s.Sample(2,p,false,true,53003)||s.reason!="older-tick")return 23;
        p.X+=8;
        if(s.Sample(4,p,false,true,71000)||s.reason!="pointer")return 24;
        if(s.Sample(50,p,false,true,96000)||s.reason!="input-tick")return 25;
        return 0;
    }
}

sealed class Schedule {
    readonly long[] last=new long[4],blocked=new long[4];
    int priority;
    public string why="";
    public void Seen(int group,long now){last[group]=now;}
    public void Skip(int group,long now){blocked[group]=now+20000;}
    public int Next(int current,int badge,int revisit,long now){
        if(current<1||current>3)throw new ArgumentException();
        int oldest=0;
        for(int n=1;n<3;n++){
            int g=(current-1+n)%3+1;
            if(blocked[g]<=now&&(oldest==0||last[g]<last[oldest]))oldest=g;
        }
        if(oldest==0)return 0;
        if(last[oldest]==0||now-last[oldest]>=45000){
            priority=0;why=last[oldest]==0?"baseline":"fair";return oldest;
        }
        if(priority<2){
            foreach(int g in new[]{badge,revisit}){
                if(g>=1&&g<=3&&g!=current&&blocked[g]<=now){
                    why=g==badge?"unread":"due";priority++;return g;
                }
            }
        }
        priority=0;why="rotate";return oldest;
    }
    public static int Test(){
        var s=new Schedule();int g=1;
        int[] visits=new int[4];
        for(int i=1;i<=4000;i++){
            s.Seen(g,i*5000);visits[g]++;
            int q=s.Next(g,1,2,i*5000);
            if(q<1||q>3||q==g)return 17;
            g=q;
        }
        if(visits[3]<500)return 18;
        s.Skip(2,21000000);
        return s.Next(1,2,2,21001000)==3?0:19;
    }
}

// Give the visible customer question a short time to finish. Never pin a slow model indefinitely.
sealed class PreviewWait {
    int room;
    long since;
    public bool Stay(int g,int state,int unread,long now){
        if(state!=1){room=0;return false;}
        if(room!=g){room=g;since=now;}
        return unread==0&&now-since<7500;
    }
    public static int Test(){
        var s=new PreviewWait();
        if(!s.Stay(1,1,0,1)||!s.Stay(1,1,0,7300)||s.Stay(1,1,0,7501))return 21;
        if(s.Stay(1,2,0,8100)||!s.Stay(1,1,0,9000)||s.Stay(1,1,2,9200))return 22;
        return 0;
    }
}
