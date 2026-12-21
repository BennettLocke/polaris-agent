using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Globalization;

// There is no constructor for a destination, body, duration or repeat count.
sealed class BatchPlan {
    public const int Count=9,First=38,Interval=30000;
    readonly string folder;
    readonly Stopwatch clock=new Stopwatch();
    public int Step { get {return Enumerable.Range(0,Count).Count(Done);} }
    public long Remaining {get{return clock.IsRunning?Math.Max(0,Interval-clock.ElapsedMilliseconds):0;}}
    public int Locked {get;private set;}
    public bool Pending {get{return Locked>=0;}}
    public static string Name(int g){
        if(g<1||g>3)throw new ArgumentException("group");
        return "北极星测试群"+(g==1?"":g.ToString());
    }
    public static int Route(int from,int to,bool search){
        Name(from);Name(to);
        if(from==to)throw new ArgumentException("already active");
        return 12+6*((from-1)*3+to-1)+(search?4:1);
    }
    static void Valid(int i){
        if(i<0||i>=Count)throw new ArgumentOutOfRangeException("slot");
    }
    static int Pair(int i){
        if(i<12||i>=66||(i%6!=1&&i%6!=4))throw new ArgumentException("route");
        int pair=(i-12)/6;
        if(pair/3==pair%3)throw new ArgumentException("same");
        return pair;
    }
    public static int Target(int i){if(i>=12)return Pair(i)%3+1;Valid(i);return (i+2)%3+1;}
    public static int Previous(int i){return Pair(i)/3+1;}
    public static string Marker(int i){Valid(i);return "北极星发送测试"+(First+i).ToString("D2");}
    string FileOf(int i,bool done){
        Valid(i);
        return Path.Combine(folder,(First+i)+(done?"-b-verified":"-a-attempt")+".stamp");
    }
    static DateTimeOffset At(string f){
        return DateTimeOffset.ParseExact(File.ReadAllText(f).Trim(),"o",CultureInfo.InvariantCulture,DateTimeStyles.None);
    }
    public bool Done(int i){return File.Exists(FileOf(i,true));}
    public string[] Events {get{return Directory.GetFiles(folder,"*.stamp").OrderBy(f=>f)
        .Select(f=>Path.GetFileNameWithoutExtension(f)+" "+At(f).ToString("o")).ToArray();}}
    static void Stamp(string file){
        using(var w=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            byte[] b=Encoding.ASCII.GetBytes(Lab.Now);
            w.Write(b,0,b.Length);w.Flush(true);
        }
    }
    public BatchPlan(string dir){
        folder=dir;Directory.CreateDirectory(dir);Locked=-1;
        int stamps=0;
        for(int i=0;i<Count;i++){
            if(!File.Exists(FileOf(i,false))){
                if(Done(i))throw new IOException("orphan");
                continue;
            }
            var at=At(FileOf(i,false));stamps++;
            if(Done(i)){
                if(At(FileOf(i,true))<at)throw new IOException("clock");
                stamps++;
            }else{
                if(Pending)throw new IOException("several unresolved sends");
                Locked=i;
            }
        }
        if(Events.Length!=stamps)throw new IOException("ledger");
        if(stamps>0)clock.Start();
    }
    public int Next(bool[] available){
        if(Pending||Remaining>0)return -1;
        for(int i=0;i<Count;i++)
            if(!Done(i)&&available[Target(i)])return i;
        return -1;
    }
    public void Reserve(int i){
        Valid(i);
        if(Pending||Done(i)||Remaining>0||Enumerable.Range(0,i).Any(j=>Target(j)==Target(i)&&!Done(j)))
            throw new InvalidOperationException("locked");
        Stamp(FileOf(i,false));Locked=i;
    }
    public void Verify(int i){
        Valid(i);
        if(i!=Locked||!File.Exists(FileOf(i,false)))throw new InvalidOperationException("not reserved");
        Stamp(FileOf(i,true));Locked=-1;clock.Restart();
    }
    public static int Test(){
        string dir=Path.Combine(Path.GetTempPath(),"Polaris17-"+Guid.NewGuid().ToString("N"));
        try{
            var q=new BatchPlan(dir);
            bool[] all={false,true,true,true};
            if(q.Next(all)!=0||q.Next(new[]{false,true,true,false})!=1)return 10;
            if(Enumerable.Range(0,Count).GroupBy(Target).Any(g=>g.Count()!=3))return 11;
            for(int k=0;k<9;k++)if(Marker(k)!="北极星发送测试"+(38+k))return 12;
            foreach(int a in Enumerable.Range(1,3))foreach(int b in Enumerable.Range(1,3))
            foreach(bool search in new[]{true,false}){
                if(a==b)continue;
                int n=Route(a,b,search);
                if(Target(n)!=b||Previous(n)!=a||search!=(n%6>=3))return 13;
                try{Marker(n);return 14;}catch(ArgumentOutOfRangeException){}
            }
            var other=new BatchPlan(dir);
            try{q.Reserve(3);return 15;}catch(InvalidOperationException){}
            q.Reserve(1);
            try{other.Reserve(1);return 16;}catch(IOException){}
            q=new BatchPlan(dir);
            if(q.Next(all)!=-1||q.Locked!=1)return 17;
            try{q.Reserve(0);return 18;}catch(InvalidOperationException){}
            q.Verify(1);
            if(q.Remaining<=0||q.Next(all)!=-1||new BatchPlan(dir).Remaining<=0)return 19;
            foreach(int i in Enumerable.Range(0,Count)){
                if(i==1)continue;
                Stamp(q.FileOf(i,false));Stamp(q.FileOf(i,true));
            }
            var closed=new BatchPlan(dir);
            if(closed.Step!=9||closed.Pending||closed.Events.Length!=18)return 20;
            foreach(int i in Enumerable.Range(0,Count)){
                try{closed.Reserve(i);return 21;}catch(InvalidOperationException){}
            }
            return 0;
        }finally{
            if(Directory.Exists(dir)){
                foreach(var f in Directory.GetFiles(dir,"*.stamp"))File.Delete(f);
                Directory.Delete(dir);
            }
        }
    }
}
