using System;
using System.Linq;

// Exactly one decision is allowed per fresh, matching frame.
sealed class Arbiter {
    public readonly long[] until=new long[4],last=new long[4];
    public readonly int[] faults=new int[4],human={-1,-1,-1,-1};
    public string reason="";
    public int job=-1;
    int urgent;
    public void Defer(int g,long now){
        BatchPlan.Name(g);
        until[g]=now+Math.Min(120000,12000*(1<<Math.Min(faults[g]++,3)));
    }
    public bool Seen(int g,long now,int replies,int judge,int fresh){
        BatchPlan.Name(g);
        bool intervened=(human[g]>=0&&replies>human[g])||(fresh>0&&judge==4);
        human[g]=replies;last[g]=now;faults[g]=0;
        if(intervened)until[g]=Math.Max(until[g],now+60000);
        return intervened;
    }
    public static bool NeedsSearch(int i){return i>=3&&i<6;}
    public int Scheduled(int active,int next,int[] candidates){
        int dest=BatchPlan.Target(next);
        if(active==dest&&NeedsSearch(next)&&candidates.Length>0){
            // Visit another due test room before a search exercise. Re-evaluate
            // unread priority and staff intervention before granting any slot.
            job=-1;reason="before-search";return candidates[0];
        }
        job=next;reason="scheduled";return dest;
    }
    public int Pick(int active,int badge,int revisit,long now,BatchPlan plan){
        BatchPlan.Name(active);
        job=-1;
        if(plan.Pending){reason="verify";return BatchPlan.Target(plan.Locked);}
        var allowed=until.Select(x=>x<=now).ToArray();
        var candidates=Enumerable.Range(1,3).Where(g=>g!=active&&allowed[g])
                .OrderBy(g=>last[g]).ThenBy(g=>(g+3-active)%3).ToArray();
        var stale=candidates.FirstOrDefault(g=>last[g]==0||now-last[g]>=90000);
        if(urgent<2&&stale==0){
            if(candidates.Contains(badge)){urgent++;reason="unread";return badge;}
            if(candidates.Contains(revisit)){urgent++;reason="due";return revisit;}
        }
        urgent=0;
        if(stale!=0){
            reason=last[stale]==0?"baseline":"fair";return stale;
        }
        job=plan.Next(allowed);
        if(job>=0)return Scheduled(active,job,candidates);
        reason="round";
        return candidates.Length==0?active:candidates[0];
    }
    public static int Test(){
        var a=new Arbiter();
        for(int g=1;g<=3;g++)a.Seen(g,1000+g,0,0,0);
        var dir=System.IO.Path.Combine(System.IO.Path.GetTempPath(),"Polaris17-"+Guid.NewGuid().ToString("N"));
        try{
            var plan=new BatchPlan(dir);
            if(a.Pick(1,2,3,2000,plan)!=2||a.reason!="unread")return 22;
            if(a.Pick(2,0,1,2001,plan)!=1||a.reason!="due")return 23;
            if(a.Pick(1,2,0,2002,plan)!=3||a.job!=0)return 24;
            for(int i=3;i<6;i++){
                int g=BatchPlan.Target(i),other=g%3+1;
                if(a.Scheduled(g,i,new[]{other})!=other||a.job!=-1)return 31;
                if(a.Scheduled(other,i,new[]{g})!=g||a.job!=i)return 32;
                if(a.Scheduled(g,i,new int[0])!=g||a.job!=i)return 33;
            }
            a.Defer(3,3000);
            if(a.Pick(2,3,0,3001,plan)!=1||a.job!=1)return 25;
            if(!a.Seen(1,3100,1,4,1)||a.Pick(2,1,0,3200,plan)!=2||a.job!=2)return 26;
            plan.Reserve(2);
            if(a.Pick(1,3,3,100000,plan)!=2||a.job!=-1)return 27;
            plan.Verify(2);
            if(a.Pick(1,3,0,101000,plan)!=2||a.reason!="fair")return 28;
            for(int i=0;i<4000;i++){
                int g=i%3+1;
                a.Seen(g,102000+i*4000L,1,0,0);
                if(i%7==3)a.Defer(1+((i+1)%3),102000+i*4000L);
                int n=a.Pick(g,1+i%5,0,102001+i*4000L,plan);
                if(n<1||n>3||a.job>=0)return 29;
            }
            return 0;
        }finally{
            foreach(var f in System.IO.Directory.GetFiles(dir,"*.stamp"))System.IO.File.Delete(f);
            System.IO.Directory.Delete(dir);
        }
    }
}
