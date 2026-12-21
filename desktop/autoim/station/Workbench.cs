using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Drawing;
using System.Windows.Forms;
using System.Security.Cryptography;

sealed partial class Watch {
    readonly CheckBox autoReload=new CheckBox(),shareDetails=new CheckBox();
    int reloads;
    string revision="",lastShared="";
    bool busyPreview;
    static long NowSec(){return (long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalSeconds;}
    static readonly string Shared=Path.Combine(Home,"cards.bin");
    static string Feedback {get{return Path.Combine(Path.GetDirectoryName(BookPath),"feedback15.dat");}}
    int TrialFlag {get{return previewOn?1:0;}}
    sealed class Card {
        public int group {get;set;}
        public string question {get;set;}
        public string actor {get;set;}
        public string sku {get;set;}
        public string draft {get;set;}
        public long until {get;set;}
        public int stock {get;set;}
        public int source {get;set;}
    }
    sealed class Note {
        public long time {get;set;}
        public string label {get;set;}
        public string edit {get;set;}
        public string evidence {get;set;}
        public Card item {get;set;}
    }
    readonly Dictionary<int,Card> cards=new Dictionary<int,Card>();
    readonly Dictionary<int,string> evidence=new Dictionary<int,string>();
    Form desk;
    string ReadRevision(){
        try{
            string tag=File.ReadAllText(Path.Combine(Home,"reload.txt")).Trim();
            if(tag.Length==32&&tag.All(Uri.IsHexDigit))return tag;
        }catch{}
        return "";
    }
    void CheckReload(){
        if(!autoReload.Checked||stopped||quitting||busyPreview||scanGroup!=0||expected!=0||
           mode=="checking"||mode=="blind"||mode=="back"||!allowed()||!WeWindow.Unlocked()||!Idle())return;
        string tag=ReadRevision();
        if(tag==""||tag==revision)return;
        revision=tag;
        Release();reloads++;
        previousDecision="";shownDraft="";box.Clear();
        next=monotonic.ElapsedMilliseconds+10000;
        flags.Text=nav="已重新加载读取器 · 第 "+reloads+" 次";
    }
    void InitDesk(){
        var open=new Button{Text="客服工作台",FlatStyle=FlatStyle.Flat,BackColor=Color.Teal,ForeColor=Color.White};
        open.SetBounds(326,13,108,34);open.FlatAppearance.BorderSize=0;
        open.Click+=(s,e)=>{
            if(desk!=null){desk.Activate();return;}
            desk=MakeDesk();desk.FormClosed+=(x,y)=>{desk=null;};
            desk.Show(FindForm());
        };
        autoReload.Text="允许 A 空闲重载读取器";autoReload.SetBounds(20,533,218,26);
        shareDetails.Text="向 A 共享测试群调试详情";shareDetails.SetBounds(254,533,266,26);
        autoReload.Checked=true;
        shareDetails.Checked=File.Exists(Path.Combine(Home,"share-tests.enabled"))&&!File.Exists(OptOut);
        shareDetails.CheckedChanged+=(s,e)=>{
            try{
                Directory.CreateDirectory(Path.GetDirectoryName(OptOut));
                if(shareDetails.Checked){if(File.Exists(OptOut))File.Delete(OptOut);}
                else File.WriteAllText(OptOut,"off");
            }catch{flags.Text="本次选择有效，但未保存共享偏好";}
            Publish(true);
        };
        Controls.AddRange(new Control[]{open,autoReload,shareDetails});
    }
    static string OptOut {get{return Path.Combine(Path.GetDirectoryName(BookPath),"private15.flag");}}
    static bool TestSlot(int i,string name){
        return i>=1&&i<=3&&name==("北极星测试群"+(i==1?"":i.ToString()));
    }
    void Publish(bool force=false){
        try{
            var rows=cards.Values.Where(c=>c.until>NowSec()&&EnabledGroup(c.group)&&TestSlot(c.group,GroupLabel(c.group))).ToArray();
            string payload=shareDetails.Checked&&previewOn&&allowed()&&!stopped&&rows.Length!=0?Json.Serialize(rows):"";
            if(payload==lastShared&&!force)return;
            byte[] buf=payload==""?new byte[0]:ProtectedData.Protect(Encoding.UTF8.GetBytes(payload),null,DataProtectionScope.LocalMachine);
            File.WriteAllBytes(Shared,buf);
            lastShared=payload;
        }catch{flags.Text="测试详情同步失败 · 本机观察不受影响";}
    }
    void TrackCase(Sample r){
        int g=r.group;
        busyPreview=N(r.visible,"pState")==1;
        foreach(int k in cards.Keys.ToArray())if(cards[k].until<=NowSec()){cards.Remove(k);evidence.Remove(k);}
        if(!previewOn||!EnabledGroup(g)||!TestSlot(g,GroupLabel(g))||r.state=="back"||r.state=="checking"||
            r.state=="blind"||r.state=="scroll"||r.state=="gap"||r.state=="shift"||expected!=0||scanGroup!=0){
            if(g>0){cards.Remove(g);evidence.Remove(g);}
            Publish();return;
        }
        if(String.IsNullOrEmpty(r.question)||N(r.visible,"judge"+g)==4){cards.Remove(g);evidence.Remove(g);}
        else{
            Card old;
            long limit=r.until>0?r.until:NowSec()+900;
            if(r.until==0&&cards.TryGetValue(g,out old)&&old.actor==r.actor&&old.question==r.question)limit=old.until;
            cards[g]=new Card{group=g,actor=r.actor,question=r.question,sku=r.sku??"",draft=r.draft??"",
                stock=N(r.visible,"pStock"),source=N(r.visible,"pSource"),until=limit};
            evidence[g]=shownDraft;
        }
        Publish();
    }
    void ResetCases(){
        busyPreview=false;cards.Clear();evidence.Clear();
        if(desk!=null)desk.Close();
        Publish(true);
    }
    static List<Note> Notes(){
        if(!File.Exists(Feedback))return new List<Note>();
        byte[] raw=ProtectedData.Unprotect(File.ReadAllBytes(Feedback),null,DataProtectionScope.CurrentUser);
        return Json.Deserialize<List<Note>>(Encoding.UTF8.GetString(raw)).Where(n=>n.time>NowSec()-604800).Take(120).ToList();
    }
    static void SaveNotes(List<Note> list){
        Directory.CreateDirectory(Path.GetDirectoryName(Feedback));
        string tmp=Feedback+"."+Guid.NewGuid().ToString("N");
        var data=ProtectedData.Protect(Encoding.UTF8.GetBytes(Json.Serialize(list.Take(120).ToArray())),null,DataProtectionScope.CurrentUser);
        try{
            File.WriteAllBytes(tmp,data);
            if(File.Exists(Feedback))File.Replace(tmp,Feedback,null);else File.Move(tmp,Feedback);
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    Form MakeDesk(){
        var f=Dialog("北极星  ·  客服工作台",818,550);
        f.AutoScaleMode=AutoScaleMode.None;
        f.ClientSize=new Size(818,550);
        var heading=new Label{Text="客服工作台     /     最近的测试问题",Font=new Font(Font.FontFamily,14,FontStyle.Bold),ForeColor=Color.Teal};
        heading.SetBounds(20,17,526,36);
        var history=new CheckBox{Text="查看本机评价记录",AutoSize=true};
        history.Location=new Point(604,23);
        var list=new ListBox{BorderStyle=BorderStyle.None,IntegralHeight=false,ItemHeight=28,HorizontalScrollbar=true};
        list.SetBounds(20,66,238,414);
        var question=new TextBox{Multiline=true,ReadOnly=true,BackColor=Color.White,ScrollBars=ScrollBars.Vertical};
        question.SetBounds(276,66,520,90);
        var response=new TextBox{Multiline=true,ReadOnly=true,BackColor=Color.White,ScrollBars=ScrollBars.Vertical};
        response.SetBounds(276,169,520,132);
        var tip=new Label{Text="评价与修改建议    ·    加密保存到本机，不发送",ForeColor=Color.Teal};
        tip.SetBounds(276,315,515,24);
        var edit=new TextBox{Multiline=true,ScrollBars=ScrollBars.Vertical,MaxLength=800};
        edit.SetBounds(276,343,520,83);
        var choice=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList};
        choice.Items.AddRange(new object[]{"建议可用","修改话术","识别有误","选款有误","库存待核","应转人工","漏答或误判"});
        choice.SelectedIndex=0;choice.SetBounds(276,446,223,30);
        var save=new Button{Text="保存评价",BackColor=Color.Teal,ForeColor=Color.White,FlatStyle=FlatStyle.Flat};
        save.SetBounds(646,439,150,41);
        var refresh=new Button{Text="刷新列表",BackColor=Color.White};
        refresh.SetBounds(20,493,125,36);
        var note=new Label{ForeColor=Color.DimGray};
        note.SetBounds(158,500,635,38);
        var entries=new List<Note>();
        Action load=()=>{
            try{
                entries=history.Checked?Notes():cards.Values.Where(c=>c.until>NowSec()).OrderBy(c=>c.group)
                    .Select(c=>new Note{item=c,evidence=evidence[c.group],edit=c.draft,label="建议可用"}).ToList();
                list.Items.Clear();question.Clear();response.Clear();edit.Clear();
                save.Enabled=!history.Checked&&entries.Count>0;
                edit.ReadOnly=history.Checked;choice.Enabled=!history.Checked;
                foreach(var row in entries)list.Items.Add("群 "+row.item.group+"   "+(history.Checked?row.label+"   ":row.item.sku+"   ")+row.item.actor);
                if(entries.Count>0)list.SelectedIndex=0;
                note.Text=entries.Count==0?"暂无记录。请勾选 MiMo 并开始观察，再刷新列表。":"当前为打开时的快照。刷新后查看最新结果，未保存的修改将清空。";
            }catch{note.Text="无法读取本机记录。";}
        };
        list.SelectedIndexChanged+=(s,e)=>{
            if(list.SelectedIndex<0)return;
            var n=entries[list.SelectedIndex];
            question.Text="测试群 "+n.item.group+"  /  "+n.item.actor+"\r\n"+n.item.question;
            response.Text=n.evidence;edit.Text=n.edit;choice.SelectedItem=n.label;
        };
        history.CheckedChanged+=(s,e)=>load();
        refresh.Click+=(s,e)=>load();
        save.Click+=(s,e)=>{
            if(history.Checked||list.SelectedIndex<0||!allowed()||stopped)return;
            try{
                var n=entries[list.SelectedIndex];
                if(n.item.until<=NowSec()){note.Text="请先刷新结果。";return;}
                var saved=Notes();
                saved.Insert(0,new Note{time=NowSec(),item=n.item,evidence=n.evidence,edit=edit.Text,label=choice.Text});
                SaveNotes(saved);note.Text="评价已加密保存。可在右上角查看记录。";save.Enabled=false;
            }catch{note.Text="保存失败，原记录仍保留。";}
        };
        choice.SelectedIndexChanged+=(s,e)=>save.Enabled=!history.Checked;
        edit.TextChanged+=(s,e)=>save.Enabled=!history.Checked;
        f.Controls.AddRange(new Control[]{heading,history,list,question,response,tip,edit,choice,save,refresh,note});
        using(var gfx=f.CreateGraphics()){
            float scale=gfx.DpiX/96f;
            if(scale!=1f)f.Scale(new SizeF(scale,scale));
        }
        load();return f;
    }
    public bool DeskCheck(bool capture){
        cards[1]=new Card{group=1,actor="示例顾客",question="@北极星 请问模拟半斤黄色还有现货吗？",sku="SJ0011",draft="目前有可用库存，请问需要多少套？",until=NowSec()+60};
        evidence[1]="群内提及 · 库存咨询 · 演示\r\n"+cards[1].draft+"\r\n依据  SJ0011 模拟半斤 黄色 · 默认销售仓有可用库存";
        using(var f=MakeDesk()){
            if(capture){
                f.Opacity=0;f.ShowInTaskbar=false;f.Show();Application.DoEvents();
                using(var b=new Bitmap(f.Width,f.Height)){f.DrawToBitmap(b,new Rectangle(Point.Empty,f.Size));b.Save(Path.Combine(Home,"desk-check.png"));}
            }
            return f.Controls.OfType<ListBox>().Single().Items.Count==1&&f.Controls.OfType<TextBox>().Count()==3;
        }
    }
}
