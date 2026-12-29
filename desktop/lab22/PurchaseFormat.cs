using System;
using System.Text.RegularExpressions;

// A four-line ERP notice is one paste. Keep the original single-line manual order format.
static class PurchaseFormat {
    const string Field=@"[0-9A-Za-z.，。！、：·（）\-\u3400-\u9fff]";
    const string Unit=@"[0-9]{1,6}(?:\.[0-9]{1,3})?(?:套|个|张|捆|斤|件|只|包|箱|袋|盒|条|本|卷|公斤|千克|克|米|瓶|对)";
    const string TestSuffix=@"（测试[0-9]{4}，请勿备货）";
    static bool Combined(string s,bool test=true){
        string[] row=s.Split('\n');
        if(row.Length!=4||!Regex.IsMatch(row[0],@"\A商品："+Field+"+$")||
           !Regex.IsMatch(row[1],@"\A颜色："+Field+"+$")||!row[2].StartsWith("进货：")||
           !Regex.IsMatch(row[3],@"\A备注：送至"+Field+@"{1,16}"+(test?TestSuffix:"")+@"\z"))return false;
        var titles=row[0].Substring(3).Split('、');
        var colors=row[1].Substring(3).Split('、');
        var amounts=row[2].Substring(3).Split('、');
        if(colors.Length<2||colors.Length>4||amounts.Length!=colors.Length||
           (titles.Length!=1&&titles.Length!=colors.Length)||Array.Exists(titles,String.IsNullOrEmpty))return false;
        for(int i=0;i<colors.Length;i++){
            if(colors[i].Length==0||!Regex.IsMatch(amounts[i],@"\A"+(titles.Length==1?Regex.Escape(colors[i]):"")+Unit+@"\z"))return false;
        }
        return true;
    }
    const string Form=@"\A商品："+Field+@"{1,20}\n颜色："+Field+
        @"{1,20}\n进货：[0-9]{1,6}(?:\.[0-9]{1,3})?(?:套|个|张|捆|斤|件|只|包|箱|袋|盒|条|本|卷|公斤|千克|克|米|瓶|对)\n备注：送至"+
        Field+@"{1,16}";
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
    internal static bool Qianniu(string s,int group){
        return group==4&&(s=="淘宝有客户咨询 已经转入您的千牛"||s=="淘宝有客户咨询，转接失败或未确认，请手动接管");
    }
    internal static bool Internal(string s){return s!=null&&(Regex.IsMatch(s,Center)||Regex.IsMatch(s,Alert));}
    internal static bool CenterCard(string s,int g){
        if(g<4||g>204||String.IsNullOrEmpty(s)||s.Length>100)return false;
        if(s.Contains("\n"))foreach(string row in s.Split('\n'))if(row.Length>32)return false;
        if(Regex.IsMatch(s,@"\A进货(?:日报|核对提醒) 20[0-9]{2}-[01][0-9]-[0-3][0-9]\n已送达[0-9]{1,5}行，待发[0-9]{1,5}行，异常[0-9]{1,5}行\n漏发[0-9]{1,5}行，差异[0-9]{1,5}行，重复[0-9]{1,5}行\n编号[0-9]{4}，详见通知中心\z"))return true;
        string old=Regex.Replace(s,@"编号(?=[0-9]{4}(原单[0-9]{4} [0-2][0-9]:[0-5][0-9]|请核对)?\z)","测试");
        return old!=s&&(Internal(old)||Duty(old,4));
    }
    const string ReminderChar=@"[A-Za-z0-9.\u3400-\u9fff·+\-/]";
    const string ReminderName=ReminderChar+@"(?:"+ReminderChar+@"| (?="+ReminderChar+@")){0,11}";
    const string ReminderGoods=ReminderChar+@"(?:"+ReminderChar+@"| (?="+ReminderChar+@")){0,15}";
    static bool ReminderItems(string[] rows,int end,int total,bool bag){
        int remaining=0;
        if(end>2){
            Match fold=Regex.Match(rows[end-1],@"\A其余 ([1-9][0-9]{0,4}) 单请在「肆计包装」小程序查看\z");
            if(fold.Success){remaining=int.Parse(fold.Groups[1].Value);end--;}
        }
        int count=end-2;
        if(count<0||count>15||count+remaining!=total)return false;
        for(int i=0;i<count;i++){
            string pat=@"\A"+(i+1)+@"\. "+ReminderName+"｜"+ReminderGoods+"(?:（"+ReminderName+
                @"）)?×[0-9]{1,6}(?:\.[0-9]{0,5}[1-9])?套\z";
            if(bag)pat=@"\A"+(i+1)+@"\. "+ReminderName+"(?:（"+ReminderName+
                @"）)?×[0-9]{1,6}(?:\.[0-9]{0,5}[1-9])?(?:[\u3400-\u9fff]{1,4}|[Pp][Cc][Ss]?)\z";
            if(!Regex.IsMatch(rows[i+2],pat))return false;
        }
        return true;
    }
    static bool PrintSpec(string value){
        if(!Regex.IsMatch(value,@"\A[一-鿿A-Za-z0-9 +()（）\[\]【】,，、.:：;；_/×*·%\-]{1,80}\z")||
           !Regex.IsMatch(value,@"[一-鿿A-Za-z]")||value!=value.Trim()||value.Contains("  "))return false;
        if(Regex.IsMatch(value,@"收件|收货|收信|寄件|买家|客户姓名|地址|住址|电话|手机|旺旺|淘宝号|账号|备注|留言|联系|姓名|身份证|证件号|邮编|门牌|小区|单元|街道|先生|女士|微信|快递|物流|运单|订单|交易编号|[省市县路街巷村镇栋楼室]|区.{0,15}[0-9]|[0-9]号|https?|www|[0-9]{7}|[0-9](?:[^一-鿿A-Za-z0-9]*[0-9]){9}|打印状态",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant))return false;
        if(Regex.IsMatch(Regex.Replace(value,@"[^一-鿿A-Za-z0-9]",""),
            @"收件|收货|地址|电话|手机|旺旺|备注|留言|联系|姓名|买家|身份证|微信|订单"))return false;
        return !Regex.IsMatch(value,@"\A[一-鿿]{1,3}\z")||Regex.IsMatch(value,@"[茶盒袋罐装包纸膜色]");
    }
    static bool PrintChecklist(string[] rows){
        if(rows.Length<4||rows.Length>21||!Regex.IsMatch(rows[0],@"\A【今日待打印快递清单】(?:（试发）)?\z"))return false;
        int end=rows.Length;
        if(Regex.IsMatch(rows[end-1],@"\A附言：[一-鿿，。！、]{1,24}\z"))end--;
        bool complete=Regex.IsMatch(rows[1],@"\A已核实待打印 [1-9][0-9]? 笔\z");
        if(!complete&&rows[--end]!="请人工核对千牛页面")return false;
        if(!Regex.IsMatch(rows[--end],@"\A上次更新：(?:未收到|20[0-9]{2}-[01][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9])\z"))return false;
        int start=2;
        if(!complete){
            if(Regex.IsMatch(rows[1],@"\A清单不全，第 (?:[1-9][0-9]?|100) 页可见 (?:[1-9][0-9]?|100) 笔，分页总数待核对\z")){
                if(rows[2]!="仅列待打及待核项，最多 15 行")return false;
                start++;
            }else return end==2&&Array.IndexOf(new[]{
                "尚无采集数据，请确认千牛页面已打开","数据已过期，请检查页面是否休眠或已关闭",
                "千牛页面已隐藏或最小化","千牛登录拦截，已停读","千牛需扫码登录，已停读",
                "千牛滑块验证拦截，已停读","千牛验证码拦截，已停读","千牛页面异常，已停读",
                "页面加载中，清单不全","页面空表，订单总数未核实","清单不全，无法核实订单","采集会话冲突，请重新配对"
            },rows[1])>=0;
        }
        if(end-start>15||end-start<(complete?1:0))return false;
        int total=int.Parse(rows[1].Split(' ')[complete?1:3]);
        if(complete&&total!=end-start)return false;
        var seen=new bool[total+1];
        for(int i=start;i<end;i++){
            Match line=Regex.Match(rows[i],@"\AB(?:0[0-9][0-9]|100) (.{1,80}) × ([1-9][0-9]{0,2}|\?)（(快递单未打|部分打印|已取号未打|打印状态不明)）\z");
            if(!line.Success||!PrintSpec(line.Groups[1].Value))return false;
            int code=int.Parse(rows[i].Substring(1,3));
            if(code<1||code>total||(complete&&seen[code]))return false;
            seen[code]=true;
            if(complete&&(line.Groups[1].Value=="规格待核"||line.Groups[2].Value=="?"||line.Groups[3].Value!="快递单未打"))return false;
        }
        return true;
    }
    internal static bool WorkReminder(string s,int group){
        if(String.IsNullOrEmpty(s)||s.Length>1800||group<1||group==4||group>204)return false;
        if(s.IndexOf('\r')>=0||s.IndexOf('@')>=0||Regex.IsMatch(s,@"[0-9]{7,}|https?|www",RegexOptions.IgnoreCase))return false;
        string[] rows=s.Split('\n');
        int n=rows.Length;
        if(rows[0].StartsWith("【今日待打印快递清单】",StringComparison.Ordinal))return PrintChecklist(rows);
        if(s.Length>1200)return false;
        bool bag=rows[0].StartsWith("【提袋丝印工单提醒 · ",StringComparison.Ordinal);
        if(n<(bag?3:4)||n>21)return false;
        Match header=Regex.Match(rows[0],@"\A【(?:UV|提袋丝印)工单提醒 · (傍晚|晚间清单|晨间排产)】20[0-9]{2}-[01][0-9]-[0-3][0-9](?:（试发）)?\z");
        if(!header.Success)return false;
        string title=header.Groups[1].Value;
        if(bag&&title=="傍晚")return n==3&&Regex.IsMatch(rows[1],@"\A当前累计未完成共 [0-9]{1,5} 单（本轮已完成 [0-9]{1,5} 单）。\z")&&
            rows[2]=="如有已做好的订单，麻烦及时在「肆计包装」小程序更新完成状态，辛苦啦！";
        if(n<4)return false;
        if(title=="傍晚")return n==4&&Regex.IsMatch(rows[1],@"\A当前累计未完成共 [0-9]{1,5} 单（今日已完成 [0-9]{1,5} 单）。\z")&&
            rows[2]=="1. 如有礼盒还未配送过去，请及时联系我们跟进；"&&
            rows[3]=="2. 如有已做好的订单，麻烦及时在「肆计包装」小程序更新完成状态，辛苦啦！";
        if(title=="晚间清单"){
            if(rows[n-1]!="如有已完成制作的订单，记得及时去「肆计包装」小程序更新状态，感谢配合！"||rows[n-2]!="")return false;
            if(n==4)return rows[1]=="当前暂无待制作未完成工单，辛苦啦！";
            Match night=Regex.Match(rows[1],@"\A当前累计待制作共 ([1-9][0-9]{0,4}) 单，以下为前 15 条未完成明细：\z");
            return night.Success&&ReminderItems(rows,n-2,int.Parse(night.Groups[1].Value),bag);
        }
        if(rows[n-1]!="做好后麻烦及时在「肆计包装」小程序更新完成状态！")return false;
        if(n==4)return rows[2]==""&&Regex.IsMatch(rows[1],@"\A早上好！上一轮共已完成 [0-9]{1,5} 单，当前暂无待制作积压单。\z");
        Match morning=Regex.Match(rows[1],@"\A早上好！上一轮共已完成 [0-9]{1,5} 单，当前累计还有 ([1-9][0-9]{0,4}) 单未制作，前 15 条待制作明细：\z");
        return morning.Success&&rows[n-3]==""&&rows[n-2]==(bag?"请按排期安排提袋丝印，辛苦啦！":"请核对一下之前未送过去的礼盒是否已配送到位，如有送到请及时安排制作；")&&
            ReminderItems(rows,n-3,int.Parse(morning.Groups[1].Value),bag);
    }
    internal static bool ChannelReply(string s,int group){
        if(String.IsNullOrEmpty(s)||s.Length>500||group<1||group==4||group>204)return false;
        if(s.IndexOf('\r')>=0||s.IndexOf('@')>=0||s.IndexOf('＠')>=0)return false;
        foreach(char c in s)if(c!='\n'&&Char.IsControl(c))return false;
        string[] rows=s.Split('\n');
        if(rows.Length<1||rows.Length>12)return false;
        if(rows.Length==1)return rows[0].Length>=1&&rows[0].Length<=28&&rows[0]==rows[0].Trim();
        foreach(string row in rows)if(row.Length==0||row.Length>36||row!=row.Trim())return false;
        return true;
    }
    internal static bool Formal(string s){
        if(String.IsNullOrEmpty(s)||s.Length>100||s.Contains("测试")||s.Contains("请勿备货")||
           s.Contains("（单号"))return false;
        foreach(string line in s.Split('\n'))if(line.Length>32)return false;
        return Regex.IsMatch(s,Form+@"\z")||Combined(s,false);
    }
    internal static bool ForRoom(string s,int group){
        if(group>4)return group<=204&&Formal(s);
        return group>0&&Valid(s)&&((group==4)==Internal(s));
    }
    internal static bool Valid(string s){
        if(String.IsNullOrEmpty(s)||s.Length>100)return false;
        if(s.IndexOf('\n')>=0){
            foreach(string row in s.Split('\n'))if(row.Length>32)return false;
            return Regex.IsMatch(s,Form+TestSuffix+@"\z")||Combined(s)||Internal(s);
        }
        return s.Length<=39&&Regex.IsMatch(s,@"\A(进货|追加|更正|取消)测试[0-9]{4}单(原[0-9]{4}单)?SJ[0-9]{3,6}"+Field+@"+(请勿备货|仅核对勿备货)\z");
    }
}