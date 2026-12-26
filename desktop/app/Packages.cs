using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Security.Cryptography;

// The installed entry stays put. A slot has an immutable content address, no archive
// paths or launch commands in the feed. Only the host changes the active pointer.
sealed class Package {
    public string channel,version,sha,commit,signature;
    public long size;
    internal const int MaxSize=32*1024*1024;
    internal static string Hash(string path){
        using(var h=SHA256.Create())using(var s=File.OpenRead(path))
            return BitConverter.ToString(h.ComputeHash(s)).Replace("-","").ToLowerInvariant();
    }
    internal static bool Id(string s){return s!=null&&Regex.IsMatch(s,@"\A[a-f0-9]{64}\z");}
    internal static Package Parse(string json){
        var p=new JavaScriptSerializer{MaxJsonLength=4096}.Deserialize<Package>(json);
        if(p==null || p.channel!=Build.Channel || !Id(p.sha) || p.size<1024 || p.size>MaxSize ||
           !Regex.IsMatch(p.commit??"", @"\A[a-f0-9]{40}\z") ||
           !Regex.IsMatch(p.version??"", @"\A(0|[1-9][0-9]{0,3})(\.(0|[1-9][0-9]{0,3})){2}\z"))
            throw new InvalidDataException("清单或通道不匹配");
        string text=String.Join("\n","polaris28",p.channel,p.version,p.sha,
            p.size.ToString(System.Globalization.CultureInfo.InvariantCulture),p.commit,"");
        using(var key=new RSACryptoServiceProvider()){
            key.PersistKeyInCsp=false;
            key.FromXmlString(Build.PublicKey);
            if(String.IsNullOrWhiteSpace(p.signature)||!key.VerifyData(Encoding.UTF8.GetBytes(text),"SHA256",Convert.FromBase64String(p.signature)))
                throw new InvalidDataException("发布签名无效");
        }
        return p;
    }
    internal void Check(string path){
        if(new FileInfo(path).Length!=size || Hash(path)!=sha)throw new InvalidDataException("更新包不完整");
        var info=FileVersionInfo.GetVersionInfo(path);
        if(info.ProductVersion!=version || info.ProductName!="Polaris-"+channel || info.Comments!=commit)
            throw new InvalidDataException("版本信息不一致");
    }
}

sealed class Slots {
    internal const string Base="base";
    internal readonly string root;
    internal string FileAt(string name){return Path.Combine(root,name);}
    internal sealed class State {
        public string current=Base,previous="",trial="",highest=Build.Number,blocked="";
        public bool booting;
    }
    internal State state;
    internal Slots(string path){
        root=path;
        Directory.CreateDirectory(root);
        string file=FileAt("versions.json");
        state=File.Exists(file)?new JavaScriptSerializer().Deserialize<State>(File.ReadAllText(file)):new State();
        if(state==null || !Valid(state.current) || state.previous!=""&&!Valid(state.previous) ||
            state.trial!=""&&!Valid(state.trial) || !Version.TryParse(state.highest,out high))
            throw new InvalidDataException("版本记录损坏，已阻止切换");
    }
    Version high;
    static bool Valid(string id){return id==Base || Package.Id(id);}
    internal void Write(string name,string value){
        string file=FileAt(name),tmp=file+"."+Guid.NewGuid().ToString("N")+".tmp";
        try{
            using(var s=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                byte[] bytes=Encoding.UTF8.GetBytes(value);
                s.Write(bytes,0,bytes.Length);s.Flush(true);
            }
            if(File.Exists(file))File.Replace(tmp,file,null);else File.Move(tmp,file);
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    internal void Log(string note){
        try{
            string f=FileAt("events.log");
            if(File.Exists(f)&&new FileInfo(f).Length>512000){
                File.Copy(f,f+".old",true);File.Delete(f);
            }
            File.AppendAllText(f,DateTime.Now.ToString("s")+" "+note+Environment.NewLine);
        }catch(IOException){}
    }
    void Save(){Write("versions.json",new JavaScriptSerializer().Serialize(state));}
    internal string PathFor(string id,string baseline){
        if(id==Base)return baseline;
        if(!Package.Id(id))throw new InvalidDataException();
        var p=Package.Parse(File.ReadAllText(FileAt(id+".json")));
        string exe=FileAt(id+".exe");
        if(p.sha!=id)throw new InvalidDataException();
        p.Check(exe);
        return exe;
    }
    internal void Stage(string json,string source){
        var p=Newer(json);
        p.Check(source);
        string slot=FileAt(p.sha+".exe");
        if(!File.Exists(slot))File.Move(source,slot);
        p.Check(slot);
        Write(p.sha+".json",json);
        Log("已验证 "+p.version);
    }
    internal Package Newer(string json){
        var p=Package.Parse(json);
        if(new Version(p.version)<=high || new Version(p.version)<=new Version(Build.Number) || p.sha==state.blocked)
            throw new InvalidDataException("无可用的新版本");
        return p;
    }
    internal void Begin(string id,string baseline){
        if(state.trial!="" || id==state.current)throw new InvalidOperationException();
        PathFor(id,baseline);
        if(id!=state.previous)Newer(File.ReadAllText(FileAt(id+".json")));
        state.trial=id;state.booting=false;Save();
    }
    internal void BeforeLaunch(){
        if(state.trial=="")return;
        if(state.booting){Reject();return;}
        state.booting=true;Save();
    }
    internal void Accept(){
        if(!state.booting||state.trial=="")throw new InvalidOperationException();
        if(state.trial!=Base){
            var p=Package.Parse(File.ReadAllText(FileAt(state.trial+".json")));
            if(new Version(p.version)>high){high=new Version(p.version);state.highest=p.version;}
        }
        state.previous=state.current;state.current=state.trial;state.trial="";
        state.booting=false;Save();Log("已切换 "+state.current);
    }
    internal void Reject(){
        state.blocked=state.trial;state.trial="";state.booting=false;Save();
        Log("启动未通过，已保留原版");
    }
    internal bool Fallback(){
        if(state.previous=="")return false;
        state.blocked=state.current;state.current=state.previous;state.previous="";
        state.trial="";state.booting=false;Save();Log("异常回退 "+state.current);
        return true;
    }
}

static class Feed {
#if QA28
    static readonly string Url=Environment.GetEnvironmentVariable("POLARIS_QA_URL")+"/"+Build.Channel+"/";
#else
    static readonly string Url="https://gitee.com/b945582097/polaris-client/raw/desktop-releases/"+Build.Channel+"/";
#endif
    internal static Uri Endpoint(string value){
        Uri uri;
        if(!Uri.TryCreate(value,UriKind.Absolute,out uri)||uri.Scheme!=Uri.UriSchemeHttps||
           uri.UserInfo!=""||uri.Query!=""||uri.Fragment!=""||!uri.AbsolutePath.EndsWith("/latest.json",StringComparison.Ordinal))
            throw new InvalidDataException("请输入有效的 HTTPS 清单地址");
        return uri;
    }
    internal static Package Online(Slots slots,string endpoint,string folder){
        Endpoint(endpoint);
        return WithFallback(()=>Download(slots,null,endpoint),()=>Download(slots,folder),!String.IsNullOrEmpty(folder));
    }
    internal static Package WithFallback(Func<Package> online,Func<Package> local,bool hasFolder){
        try{return online();}
        catch(WebException ex){
            if(!hasFolder||(ex.Status!=WebExceptionStatus.ConnectFailure&&ex.Status!=WebExceptionStatus.Timeout&&
                ex.Status!=WebExceptionStatus.NameResolutionFailure))throw;
            return local();
        }
    }
    static Stream Read(string dir,string file,long max,string endpoint){
        if(dir!=null)return File.OpenRead(Path.Combine(dir,file));
        ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
        var req=(HttpWebRequest)WebRequest.Create(endpoint==null?Url+file:new Uri(Endpoint(endpoint),file).AbsoluteUri);
        req.AllowAutoRedirect=false;req.Timeout=15000;req.ReadWriteTimeout=15000;
        req.CachePolicy=new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
        var res=(HttpWebResponse)req.GetResponse();
        if(res.StatusCode!=HttpStatusCode.OK||res.ContentLength>max){res.Close();throw new InvalidDataException();}
        return res.GetResponseStream();
    }
    static void Copy(Stream input,Stream output,long max){
        var buffer=new byte[32768];int n;var time=Stopwatch.StartNew();
        while((n=input.Read(buffer,0,buffer.Length))>0){
            if((max-=n)<0||time.Elapsed.TotalSeconds>75)throw new InvalidDataException("下载超出限制");
            output.Write(buffer,0,n);
        }
    }
    internal static Package Download(Slots slots,string dir,string endpoint=null){
        string json;
        using(var s=Read(dir,"latest.json",4096,endpoint))using(var m=new MemoryStream()){
            Copy(s,m,4096);json=Encoding.UTF8.GetString(m.ToArray());
        }
        var p=slots.Newer(json);
        string temp=slots.FileAt(Guid.NewGuid().ToString("N")+".part");
        try{
            using(var input=Read(dir,p.sha+".exe",p.size,endpoint))
            using(var output=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))Copy(input,output,p.size);
            slots.Stage(json,temp);
            return p;
        }finally{if(File.Exists(temp))File.Delete(temp);}
    }
}