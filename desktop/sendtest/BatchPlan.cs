using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

// A single sealed run, even across process restarts. No free text or remote jobs.
sealed class BatchPlan {
#if LAB16
    public const int Count=30, First=8, Interval=30000;
#else
    public const int Count=6, First=2, Interval=30000;
#endif
    static readonly int[] Route={2,3,1,2,3,1};
    public static int Target(int step){return Route[step%6];}
    public static string Name(int group){
        if(group<1||group>3)throw new ArgumentOutOfRangeException();
        return "北极星测试群"+(group==1?"":group.ToString());
    }
    public static string Marker(int step){
#if LAB16
        if(step>=Count&&step<Count+6)return "北极星草稿测试88";
#endif
        if(step<0||step>=Count)throw new ArgumentOutOfRangeException();
        return "北极星发送测试"+(step+First).ToString("D2");
    }
    public static int Previous(int step){return Route[(step+5)%6];}
    readonly string root;
    readonly Stopwatch wait=new Stopwatch();
    public int Step {get;private set;}
    public bool Pending {get;private set;}
    public long Remaining {get{return wait.IsRunning?Math.Max(0,Interval-wait.ElapsedMilliseconds):0;}}
    public string[] Events {get{
        return Directory.GetFiles(root,"*.stamp").OrderBy(s=>s).Select(x=>
            Path.GetFileNameWithoutExtension(x)+" "+Stamp(x)).ToArray();
    }}
    string PathOf(int step,bool done){
        return Path.Combine(root,(step+First).ToString("D2")+(done?"-b-verified":"-a-attempt")+".stamp");
    }
    static string Stamp(string path){
        string data=File.ReadAllText(path,Encoding.ASCII);
        DateTimeOffset stamp;
        if(!DateTimeOffset.TryParseExact(data,"o",System.Globalization.CultureInfo.InvariantCulture,
             System.Globalization.DateTimeStyles.None,out stamp))throw new IOException("stamp");
        return data;
    }
    static void Write(string path){
        using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            var bytes=Encoding.ASCII.GetBytes(DateTimeOffset.Now.ToString("o"));
            f.Write(bytes,0,bytes.Length);
            f.Flush(true);
        }
    }
    public BatchPlan(string dir){
        root=dir;
        Directory.CreateDirectory(root);
        for(int i=0;i<Count;i++){
            bool attempt=File.Exists(PathOf(i,false)),done=File.Exists(PathOf(i,true));
            if(!attempt&&!done)continue;
            if(!attempt||i!=Step||Pending)throw new IOException("order");
            Stamp(PathOf(i,false));
            if(done){Stamp(PathOf(i,true)); Step++;}
            else Pending=true;
        }
        // Restart waits a fresh interval. Changing the system clock never shortens it.
        if(Step>0&&!Pending&&Step<Count)wait.Start();
    }
    public void Reserve(int i){
        if(i!=Step||Pending||i>=Count||Remaining>0)throw new InvalidOperationException("locked");
        Write(PathOf(i,false));
        Pending=true;
    }
    public void Verify(int i){
        if(i!=Step||!Pending||!File.Exists(PathOf(i,false)))throw new InvalidOperationException("order");
        Write(PathOf(i,true));
        Step++;
        Pending=false;
        wait.Restart();
    }
    public static int Test(){
        string dir=Path.Combine(Path.GetTempPath(),"Polaris-"+Guid.NewGuid().ToString("N"));
        try{
            if(!Route.SequenceEqual(new[]{2,3,1,2,3,1})||Interval!=30000||
                    Enumerable.Range(0,Count).Select(Marker).Distinct().Count()!=Count||
                    Enumerable.Range(0,Count).GroupBy(Target).Any(g=>g.Count()!=Count/3))return 1;
            var first=new BatchPlan(dir);
            var parallel=new BatchPlan(dir);
            try{first.Reserve(1);return 2;}catch(InvalidOperationException){}
            first.Reserve(0);
            try{parallel.Reserve(0);return 3;}catch(IOException){}
            var resumed=new BatchPlan(dir);
            if(!resumed.Pending||resumed.Step!=0)return 4;
            try{resumed.Reserve(0);return 5;}catch(InvalidOperationException){}
            resumed.Verify(0);
            try{resumed.Reserve(1);return 6;}catch(InvalidOperationException){}
            var again=new BatchPlan(dir);
            if(again.Pending||again.Step!=1||again.Remaining<=0||again.Events.Length!=2)return 7;
            for(int i=1;i<Count;i++){ Write(again.PathOf(i,false));Write(again.PathOf(i,true)); }
            var closed=new BatchPlan(dir);
            if(closed.Pending||closed.Step!=Count||closed.Events.Length!=2*Count)return 8;
            try{closed.Reserve(Count);return 9;}catch(InvalidOperationException){}
            return 0;
        }finally{
            if(Directory.Exists(dir)){
                foreach(string s in Directory.GetFiles(dir,"*.stamp"))File.Delete(s);
                Directory.Delete(dir);
            }
        }
    }
}
