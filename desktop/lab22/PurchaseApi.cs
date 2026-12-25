using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Web.Script.Serialization;
using Row=System.Collections.Generic.Dictionary<string,object>;

static class PurchaseData {
    internal static string S(this Row r,string key) {
        object value;
        return r!=null && r.TryGetValue(key,out value)?Convert.ToString(value):"";
    }
    internal static long N(this Row r,string key) {
        long value;
        return Int64.TryParse(r.S(key),out value)?value:0;
    }
    internal static bool Yes(this Row r,string key) {
        return r!=null && r.ContainsKey(key) && true.Equals(r[key]);
    }
    internal static Row Get(this Row r,string key) {
        return r!=null && r.ContainsKey(key)?r[key] as Row:null;
    }
    internal static IEnumerable<Row> Rows(this Row r,string key) {
        return r!=null && r.ContainsKey(key)?((IEnumerable)r[key]).Cast<Row>():Enumerable.Empty<Row>();
    }
    internal static string Stamp(long t) {
        return t<=0?"—":DateTimeOffset.FromUnixTimeSeconds(t).ToOffset(TimeSpan.FromHours(8)).ToString("MM-dd HH:mm:ss");
    }
    internal static string[] Groups={"北极星测试群","北极星测试群2","北极星测试群3"};
    internal static string Destination(Row j) {
        long g=j.N("room");
        if(g==4&&j.Get("center31")!=null)return j.Get("center31").S("group");
        if(g>=5&&g<=204&&j.S("kind")=="进货"&&j.Get("supplier")!=null)return j.Get("supplier").S("group");
        if(j.S("kind")=="工作提醒"&&j.Get("work_reminder")!=null)return j.Get("work_reminder").S("group");
        if(j.S("kind")=="大脑回复"&&j.Get("channel_reply")!=null)return j.Get("channel_reply").S("group");
        if(g>=5&&g<=204&&j.S("kind")=="下班回复"&&j.Get("duty").N("room")==g)return j.Get("duty").S("group");
        return g==4&&(j.S("kind")=="值班提醒"||j.S("kind")=="内部通知"||j.S("kind")=="群定位"||j.S("kind")=="异常提醒")?"北极星通知中心":g>=1 && g<=3?Groups[g-1]:"未识别群";
    }
    internal static bool Online(Row snapshot) {
        Row device=snapshot.Get("device");
        var age=snapshot.N("now")-device.N("at");
        return device.S("version")=="0.25.1" && age>=0 && age<22;
    }
    internal static string CheckPlan(Row plan,Row route,int vendor,int[] ids) {
        Row[] jobs=plan.Rows("parts").ToArray();
        if(jobs.Length!=ids.Length || ids.Length<1 || ids.Length>10 || ids.Distinct().Count()!=ids.Length ||
           plan.S("token").Length==0 || !Groups.Contains(route.S("group")))throw new InvalidDataException();
        for(int i=0;i<jobs.Length;i++){
            var j=jobs[i];string msg=j.S("text");
            if(j.N("vendor")!=vendor || j.N("receipt_id")!=ids[i] || Destination(j)!=route.S("group")
                || PurchaseFormat.Internal(msg) || !PurchaseFormat.Valid(msg))throw new InvalidDataException();
        }
        return String.Join("\r\n\r\n",jobs.Select(j=>j.S("text").Replace("\n","\r\n")));
    }
}

// Only the signed-in user's web permissions are used. No station secrets or persistent login.
sealed class PurchaseApi {
#if PREVIEW
    internal Row Login(string name,string password){throw new UnauthorizedAccessException();}
    internal Row Call(object body=null){throw new UnauthorizedAccessException();}
#else
    const string Origin="https://ai.513sjbz.com";
    static PurchaseApi(){
        // Framework 4.x launchers can otherwise inherit the legacy TLS default.
        if((int)ServicePointManager.SecurityProtocol!=0)
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
    }
    readonly CookieContainer cookies=new CookieContainer();
    internal Row Login(string name,string password) {
        Request("/api/web-auth/login",new {username=name,password=password});
        return Call();
    }
    internal Row Call(object body=null) {return Request("/api/polaris/purchase",body);}
    Row Request(string path,object body) {
        var req=(HttpWebRequest)WebRequest.Create(Origin+path);
        var json=new JavaScriptSerializer();
        req.AllowAutoRedirect=false;
        req.CookieContainer=cookies;
        req.Timeout=14000;req.ReadWriteTimeout=14000;
        req.Accept="application/json";
        req.Headers["Cache-Control"]="no-store";
        req.Headers["Origin"]=Origin;
        if(path=="/api/polaris/purchase")req.Headers["X-Polaris-Admin"]="1";
        try {
            if(body!=null){
                byte[] bytes=Encoding.UTF8.GetBytes(json.Serialize(body));
                req.Method="POST";req.ContentType="application/json";
                req.ContentLength=bytes.Length;
                using(var stream=req.GetRequestStream())stream.Write(bytes,0,bytes.Length);
            }
            using(var res=(HttpWebResponse)req.GetResponse()){
                if(res.StatusCode!=HttpStatusCode.OK || !res.ContentType.StartsWith("application/json"))throw new InvalidDataException();
                using(var reader=new StreamReader(res.GetResponseStream(),Encoding.UTF8))
                    return json.Deserialize<Row>(reader.ReadToEnd());
            }
        }catch(WebException ex){
            using(var res=ex.Response as HttpWebResponse){
                if(res==null)throw;
                if(res.StatusCode==HttpStatusCode.Unauthorized || res.StatusCode==HttpStatusCode.Forbidden)
                    throw new UnauthorizedAccessException();
                if(path=="/api/web-auth/login")throw new ApplicationException("登录未通过，请检查网站账号和密码。");
                if(res.StatusCode==HttpStatusCode.BadRequest){
                    using(var reader=new StreamReader(res.GetResponseStream(),Encoding.UTF8)){
                        string error=json.Deserialize<Row>(reader.ReadToEnd()).S("error");
                        if(error.Length>0 && error.Length<=100)throw new ApplicationException(error);
                    }
                }
                throw;
            }
        }
    }
#endif
}
