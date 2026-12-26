using System;
using System.Drawing;

// Keep observations alive. Only navigation is gated. No keyboard contents are captured.
sealed class InputGuard {
    long until;
    long lastHumanAt;
    uint tick;
    bool first=true;
    Point cursor;
    public string reason="initial";
    public int holds,smallMoves,syntheticInputs;
    public long Remaining(long now){return Math.Max(0,until-now);}
    public bool SendIdle(long now){return now>=until&&HumanIdle(3000,now);}
    public bool HumanIdle(long minIdleMs,long now){return !first&&now-lastHumanAt>=minIdleMs;}
    public bool ReleaseForegroundHold(long now,long minHumanIdleMs=2000){
        if(first||reason!="foreground"||!HumanIdle(minHumanIdleMs,now))return false;
        until=Math.Min(until,now);
        return true;
    }
    // Precisely absorb our own SendInput timestamps (Ctrl+A, BackSpace, Delete, Ctrl+V, Esc)
    // so GetLastInputInfo never causes the dedicated station script to lock itself out.
    public bool RecordSyntheticInput(uint before,uint stamp,uint after,Point start,Point end,long now,
                                     string kind="sendinput",bool allowDuringForegroundHold=false){
        bool fgAllowed=allowDuringForegroundHold&&reason=="foreground"&&HumanIdle(2000,now);
        bool clearAllowed=(kind=="clear-1"||kind=="clear-2")&&HumanIdle(2000,now);
        if(first||(now<until&&!fgAllowed&&!clearAllowed)||tick!=before||start!=cursor||end!=start)return false;
        if(after!=before&&(after!=stamp||unchecked((int)(stamp-before))<=0))return false;
        tick=after;
        syntheticInputs++;
        return true;
    }
#if LAB22
    public bool Pasted(uint before,uint stamp,uint after,Point start,Point end,long now){
        if(unchecked((int)(stamp-before))<=0||after!=stamp)return false;
        return RecordSyntheticInput(before,stamp,after,start,end,now,"paste",false);
    }
    public static bool TestPaste(){
        return TestSyntheticInput();
    }
#endif
    public static bool TestSyntheticInput(){
        var s=new InputGuard();var p=new Point(10,10);
        s.Sample(100,p,false,true,0);
        if(s.RecordSyntheticInput(100,3500,3500,p,p,2999,"paste"))return false;
        if(s.RecordSyntheticInput(100,3500,3501,p,p,3600,"paste"))return false;
        if(s.RecordSyntheticInput(100,3500,3500,p,new Point(11,10),3600,"paste"))return false;
        if(!s.RecordSyntheticInput(100,3500,3500,p,p,3600,"ctrl-a"))return false;
        if(!s.RecordSyntheticInput(3500,3520,3520,p,p,3620,"backspace"))return false;
        if(!s.RecordSyntheticInput(3520,3540,3540,p,p,3640,"delete"))return false;
        if(!s.RecordSyntheticInput(3540,3580,3580,p,p,3680,"paste"))return false;
        if(!s.Sample(3580,p,false,true,3681))return false;
        if(s.Sample(3682,p,false,true,3682))return false;
        // Foreground-only hold releases cleanly without synthetic ESC once human has been idle >= 2s.
        if(!s.Sample(3682,p,false,true,8682))return false;
        if(s.Sample(3682,p,false,false,8700)||s.reason!="foreground")return false;
        if(!s.ReleaseForegroundHold(8760,2000))return false;
        return s.Sample(3682,p,false,true,8760)&&s.syntheticInputs==4;
    }
    public bool Sample(uint current,Point position,bool buttons,bool foreground,long now){
        bool humanInput=!first&&(current!=tick||position!=cursor||buttons);
        bool change=first||humanInput||!foreground;
        if(change){
            bool jitter=!first&&foreground&&!buttons&&position!=cursor&&
                Math.Abs(position.X-cursor.X)<=3&&Math.Abs(position.Y-cursor.Y)<=3;
            long wait=first?3000:jitter?3500:5000;
            if(first||now>=until)holds++;
            if(jitter)smallMoves++;
            if(first||humanInput)lastHumanAt=now;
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
        if(s.Sample(2,p,false,true,6800)||s.Sample(2,p,false,true,11799)||!s.Sample(2,p,false,true,11800))return 13;
        if(s.Sample(2,p,true,true,13000)||s.Sample(2,p,false,false,18000))return 14;
        p.X++;
        if(s.Sample(3,p,false,true,20000)||s.Sample(3,p,false,true,23499))return 15;
        if(!s.Sample(3,p,false,true,23500))return 16;
        if(s.Sample(2,p,false,true,23503)||s.reason!="older-tick")return 23;
        p.X+=8;
        if(s.Sample(4,p,false,true,29000)||s.reason!="pointer")return 24;
        if(s.Sample(50,p,false,true,35000)||s.reason!="input-tick")return 25;
        if(!s.HumanIdle(2000,37000)||s.HumanIdle(2000,36999))return 26;
        if(!TestSyntheticInput())return 27;
        if(s.SendIdle(37999)||!s.SendIdle(40000))return 28;
        var proof=new SendRecovery(0);
        if(proof.RetryDraft(1000,true))return 31;
        proof.Interrupted=true;
        if(proof.RetryDraft(5000,true)||proof.RetryDraft(6000,true)||
           !proof.RetryDraft(7000,true)||proof.RetryDraft(9000,true))return 32;
        return 0;
    }
}

// One reservation, one original hotkey and at most one proven retained-draft retry.
// Never restart the budget on new input. A missing OCR result is not negative proof.
sealed class SendRecovery {
    public readonly long deadline;
    long firstProof=-1;
    public bool Interrupted,Retried;
    public bool CanRetry {get{return Interrupted&&!Retried&&!blocked;}}
    bool blocked;
    public SendRecovery(long now){deadline=now+22000;}
    public void BlockRetry(){blocked=true;}
    public bool RetryDraft(long now,bool unchanged){
        if(!unchanged)BlockRetry();
        if(!CanRetry||now>=deadline-5000)return false;
        if(firstProof<0)firstProof=now;
        if(now-firstProof<1500)return false;
        Retried=true;
        return true;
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
