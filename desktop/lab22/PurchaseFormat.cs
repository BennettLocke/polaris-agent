using System;
using System.Text.RegularExpressions;

// A four-line ERP notice is one paste. Keep the original single-line manual order format.
static class PurchaseFormat {
    const string Field=@"[0-9A-Za-z.，。！、：·（）\-\u3400-\u9fff]";
    const string Form=@"\A商品："+Field+@"{1,20}\n颜色："+Field+
        @"{1,20}\n进货：[0-9]{1,6}(?:\.[0-9]{1,3})?(?:套|个|张|捆|斤|件|只|包|箱|袋|盒|条|本|卷|公斤|千克|克|米|瓶|对)\n备注：送至"+
        Field+@"{1,16}（测试[0-9]{4}，请勿备货）\z";
    const string Center=@"\A进货(?:通知已发送|已入库|通知待核对|通知未发出)\n(?:厂家："+Field+@"{1,24}，送至"+Field+@"{1,20}\n商品："+Field+@"{3,29}|商品："+Field+@"{3,29}\n厂家："+Field+@"{1,24}，送至"+Field+@"{1,20})\n测试[0-9]{4}原单[0-9]{4} [0-2][0-9]:[0-5][0-9]\z";
    const string Alert=@"\A(?:模拟异常|进货异常)：(?:未找到厂家|厂家归属冲突|厂家未绑定群|群聊未找到|存在同名群|搜索结果不确定|商品资料异常|发送待核对|确认未发送|通知已过期|设备恢复|群配置变化)\n商品："+Field+@"{1,23}\n说明："+Field+@"{1,22}\n测试[0-9]{4}请核对\z";
    internal static bool Duty(string s,int group){
        if(String.IsNullOrEmpty(s))return false;
        if(group==4)return Regex.IsMatch(s,@"\A值班待跟进，[\u3400-\u9fffA-Za-z0-9（）()【】· _\-&+]{2,24}有新消息，测试[0-9]{4}\z");
        if(group<1||group>204)return false;
        return Array.IndexOf(new[]{
            "收到，设计师已下班，我已通知同事，明天上班后会尽快联系您。",
            "收到，我已通知同事，设计师今天上班后会尽快联系您。",
            "早上好，设计师即将上班，我已通知同事，稍后会联系您。",
            "收到，已通知设计师，明天上班后联系您。",
            "收到，已通知设计师，今天上班后联系您。",
            "早上好，设计师即将上班，稍后联系您。"
        },s)>=0;
    }
    internal static bool Internal(string s){return s!=null&&(Regex.IsMatch(s,Center)||Regex.IsMatch(s,Alert));}
    internal static bool Valid(string s){
        if(String.IsNullOrEmpty(s)||s.Length>100)return false;
        if(s.IndexOf('\n')>=0){
            foreach(string row in s.Split('\n'))if(row.Length>32)return false;
            return Regex.IsMatch(s,Form)||Internal(s);
        }
        return s.Length<=39&&Regex.IsMatch(s,@"\A(进货|追加|更正|取消)测试[0-9]{4}单(原[0-9]{4}单)?SJ[0-9]{3,6}"+Field+@"+(请勿备货|仅核对勿备货)\z");
    }
}