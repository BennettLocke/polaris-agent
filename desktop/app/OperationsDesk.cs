using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Collections.Generic;
using Row=System.Collections.Generic.Dictionary<string,object>;
using PD=PurchaseData;

sealed partial class PurchaseDesk:Form {
    static readonly Color Ink=Color.FromArgb(21,54,69), Teal=Color.FromArgb(0,111,104), Bg=Color.FromArgb(240,245,246),
        Pale=Color.FromArgb(224,242,240), Muted=Color.FromArgb(79,104,117);
    static string Lines(string text){return text.Replace("\r\n","\n").Replace("\n","\r\n");}
    static readonly Dictionary<string,string> States=new Dictionary<string,string>{
        {"located","定位成功"},{"lookup_failed","定位失败"},{"queued","等待发送"},{"reserved","核对输入"},{"submitted","提交待回读"},{"confirmed","B 已回读"},
        {"review","需要核对"},{"verified","人工已核实"},{"unsent","确认未发"},{"cancelled","已取消"},{"expired","已过期"},{"skipped","仅记录"}};
    static string State(Row row){string s=row.S("state");return States.ContainsKey(s)?States[s]:"未知";}
    Label L(Control parent,string text,int x,int y,int w,int h,float size,bool bold=false){
        var l=new Label{Text=text,Bounds=new Rectangle(x,y,w,h),TextAlign=ContentAlignment.MiddleLeft,ForeColor=bold?Ink:Muted,
            Font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular),AutoEllipsis=true,UseMnemonic=false};
        parent.Controls.Add(l);return l;
    }
    Button B(Control parent,string text,int x,int y,int w,Action action,bool primary=false){
        var b=new Button{Text=text,Bounds=new Rectangle(x,y,w,35),BackColor=primary?Teal:Pale,ForeColor=primary?Color.White:Teal,
            Cursor=Cursors.Hand,FlatStyle=FlatStyle.Flat,UseVisualStyleBackColor=false};
        b.FlatAppearance.BorderSize=0;
        if(primary)b.EnabledChanged+=delegate{b.BackColor=b.Enabled?Teal:Bg;};
        b.Click+=delegate{action();};parent.Controls.Add(b);return b;
    }
    void Box(Control parent,Control c,int x,int y,int w){
        c.Bounds=new Rectangle(x,y,w,29);parent.Controls.Add(c);
        if(c is ComboBox)((ComboBox)c).DropDownStyle=ComboBoxStyle.DropDownList;
    }
    TabPage Tab(string title){
        var p=new TabPage(title){BackColor=Color.White};tabs.TabPages.Add(p);return p;
    }
    void Table(Control p,ListView v,int y,int h,string headers,params int[] sizes){
        v.Bounds=new Rectangle(17,y,895,h);v.Tag=sizes;v.View=View.Details;v.FullRowSelect=true;v.MultiSelect=false;
        v.HeaderStyle=ColumnHeaderStyle.Nonclickable;v.HideSelection=false;v.ForeColor=Ink;v.BorderStyle=BorderStyle.FixedSingle;
        int i=0;foreach(string title in headers.Split('|'))v.Columns.Add(title,sizes[i++]);
        p.Controls.Add(v);
    }
    static ListViewItem Add(ListView v,Row r,params string[] values) {
        var item=new ListViewItem(values){Tag=r};
        item.BackColor=v.Items.Count%2==0?Color.White:Bg;v.Items.Add(item);return item;
    }

    readonly TabControl tabs=new TabControl();
    readonly ListView jobs=new ListView(), vendors=new ListView(), groups=new ListView(), cases=new ListView();
    readonly TextBox jobQuery=new TextBox(), factoryQuery=new TextBox(), groupQuery=new TextBox();
    readonly ComboBox filter=new ComboBox();
    readonly Timer timer=new Timer{Interval=15000};
    readonly Button login,refresh,pause,cancel,confirm,unsent;
    readonly Label info,status,stats,center,duty,detail,open;
    Row data;
    PurchaseApi api;
    bool busy,modal,closed;
    string error="";
    internal bool Editing{get{return busy||modal;}}
    internal string Connection{get{
        if(data==null)return "登录网站后查看通知记录与设置";
        var worker=data.Get("device").Get("health33");
        var alarm=data.Get("assurance").S("alert");
        return (PD.Online(data)?"B 在线":"B 离线")+" "+worker.S("v")+"    "+(data.Yes("paused")?"队列已暂停":"队列已开启")+
            (alarm!=""?"    "+alarm:"    最近同步 "+PD.Stamp(data.N("now")));
    }}
    internal int PageCount{get{return tabs.TabCount;}}
    internal bool SafeExample{get{return api==null&&data==null&&!Editing;}}
    internal void DisposeDesk(){closed=true;timer.Dispose();api=null;data=null;Dispose();}
    internal void Visit(int page){tabs.SelectedIndex=page;Gates();}
    static string Join(Row r,string k,string sep="，"){
        return r!=null&&r.ContainsKey(k)&&r[k]!=null?String.Join(sep,((System.Collections.IEnumerable)r[k]).Cast<object>()):"";
    }
    static Row Chosen(ListView v){return v.SelectedItems.Count==1?(Row)v.SelectedItems[0].Tag:null;}
    static bool Match(string text,TextBox q){return text.IndexOf(q.Text.Trim(),StringComparison.OrdinalIgnoreCase)>=0;}
    static void Fill(ListView v,string key,Action render){
        var previous=Chosen(v);
        int top=v.TopItem==null?0:v.TopItem.Index;
        v.BeginUpdate();
        try{
            v.Items.Clear();render();
            if(previous!=null)foreach(ListViewItem i in v.Items)
                if(((Row)i.Tag).S(key)==previous.S(key)){i.Selected=true;break;}
        }finally{v.EndUpdate();}
        if(top>0&&top<v.Items.Count)v.TopItem=v.Items[top];
    }
    internal PurchaseDesk(){
        SuspendLayout();
        AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;
        ClientSize=new Size(978,676);BackColor=Bg;ForeColor=Ink;
        Font=new Font("Microsoft YaHei UI",10);
        L(this,"通知中心",23,12,200,42,17,true);
        status=L(this,"",24,55,900,29,10);
        login=B(this,"登录网站",607,18,112,SignIn,true);
        refresh=B(this,"刷新",730,18,90,()=>Read());
        pause=B(this,"暂停队列",830,18,114,()=>Save(new{op="pause",value=!data.Yes("paused")},
             data.Yes("paused")?"恢复后将发送有效期内的待发通知，继续吗？":"暂停通知和值班？已提交的消息可能仍会送达。"));
        tabs.Bounds=new Rectangle(22,95,934,526);tabs.SizeMode=TabSizeMode.Fixed;tabs.ItemSize=new Size(181,39);
        Controls.Add(tabs);
        var r=Tab("通知记录");
        stats=L(r,"",17,6,890,32,10,true);
        B(r,"对账与工位",17,42,130,ShowAudit);
        B(r,"近 7 天进货",155,42,135,ShowWeek);
        L(r,"编号、厂家或群名",303,43,141,30,10);
        Box(r,jobQuery,448,43,293);Box(r,filter,753,43,157);
        filter.Items.AddRange(new[]{"全部","待发送","待核对","已送达","未发送"});filter.SelectedIndex=0;
        jobQuery.TextChanged+=delegate{Jobs();};filter.SelectedIndexChanged+=delegate{Jobs();};
        Table(r,jobs,85,225,"时间|编号|类型|接收群|发送状态|内容",143,65,95,185,125,250);
        detail=L(r,"",17,318,640,145,10);detail.TextAlign=ContentAlignment.TopLeft;
        cancel=B(r,"取消发送",726,325,180,()=>Decide("cancel","取消发送"));
        confirm=B(r,"确认已发送",726,370,180,()=>Decide("verified","确认已发送"));
        unsent=B(r,"确认未发送",726,415,180,()=>Decide("unsent","确认未发送"));
        jobs.SelectedIndexChanged+=delegate{JobDetail();};
        var v=Tab("进货管理");
        L(v,"搜索厂家或进货群",17,17,160,29,10);Box(v,factoryQuery,176,17,292);
        B(v,"发送记录",480,14,129,()=>Browse(false));
        B(v,"通用模板",623,14,126,()=>Factory(0));B(v,"编辑厂家",760,14,151,EditFactory,true);
        Table(v,vendors,64,361,"厂家|企业微信群|通知模板|自动通知",206,347,140,170);
        L(v,"双击厂家可修改群名、开关和模板。正式群由 B 搜索核实，仅通知核实后的新进货。",17,431,886,36,10);
        vendors.DoubleClick+=delegate{EditFactory();};factoryQuery.TextChanged+=delegate{Factories();};
        var c=Tab("内部通知");
        L(c,"内部工作群",25,21,440,40,14,true);
        center=L(c,"",25,77,850,273,11);center.TextAlign=ContentAlignment.TopLeft;
        B(c,"设置内部通知",25,365,170,Center,true);
        var d=Tab("群聊与值班");
        duty=L(d,"",17,11,717,65,10,true);B(d,"值班设置",763,20,145,Shift,true);
        L(d,"搜索群聊",17,91,100,30,10);Box(d,groupQuery,120,89,297);
        B(d,"白天观察设置",430,87,156,Global35);B(d,"查看问答",600,87,148,()=>Browse(true));
        B(d,"内部人员名单",763,87,145,Staff);
        Table(d,groups,136,319,"群名称|群类型|值班|消息状态",225,110,108,422);
        groupQuery.TextChanged+=delegate{Groups();};
        var e=Tab("异常处理");
        open=L(e,"",17,8,895,43,10,true);
        Table(e,cases,60,328,"时间|单号|厂家|商品|原因|状态",144,76,137,157,235,115);
        B(e,"查看通知记录",17,411,165,()=>Visit(0));B(e,"检查厂家绑定",196,411,165,CaseVendor);
        B(e,"忽略本次",603,411,134,()=>Resolve("已忽略"));B(e,"标记已处理",751,411,160,()=>Resolve("已处理"),true);
        info=L(this,"",24,627,910,37,10);
        timer.Tick+=delegate{if(Visible&&api!=null&&!Editing)Read();};
        Shown+=delegate{
            // The host and embedded form both receive a DPI resize for the tab strip.
            // Align it to the scaled controls instead of applying the system factor twice.
            int margin=Math.Max(6,status.Height/3);
            tabs.SetBounds(status.Left,status.Bottom+margin,pause.Right-status.Left,info.Top-status.Bottom-2*margin);
            int width=tabs.ClientSize.Width;
            tabs.ItemSize=new Size((width-14)/5,Math.Max(38,width*39/934));
            foreach(var vList in new[]{jobs,vendors,groups,cases}){
                int[] ratios=(int[])vList.Tag;
                for(int i=0;i<ratios.Length;i++)
                    vList.Columns[i].Width=(vList.Width-SystemInformation.VerticalScrollBarWidth-6)*ratios[i]/ratios.Sum();
            }
        };
        ResumeLayout(true);
        Gates();
    }
    void Gates(){
        status.Text=Connection;
        tabs.Enabled=data!=null&&!busy;
        if(data==null){
            stats.Text="登录网站后，在这里查看当天的通知数量与发送结果。";
            detail.Text="仅网站管理员可以管理进货、内部通知和值班。";
        }
        pause.Text=data.Yes("paused")?"恢复队列":"暂停队列";
        pause.Enabled=refresh.Enabled=tabs.Enabled;
        login.Text=api==null?"登录网站":"退出登录";
#if PREVIEW
        login.Enabled=false;status.Text="离线演练版，无法登录网站或发送通知。";
#else
        login.Enabled=!busy;
#endif
        info.ForeColor=error==""?Muted:Color.Firebrick;
        info.Text=busy?"正在同步…":error!=""?error:"通知与值班共用网站设置。退出网站登录后，本机执行器仍按已保存的规则运行。";
    }
    async void Read(object change=null,PurchaseApi candidate=null,string user=null,string password=null){
        if(Editing||closed||(candidate==null&&api==null))return;
        busy=true;Gates();
        try{
            var fresh=await Task.Run(delegate{
                if(candidate!=null)return candidate.Login(user,password);
                if(change!=null)api.Call(change);
                return api.Call();
            });
            if(closed)return;
            if(candidate!=null)api=candidate;
            if(change!=null||candidate!=null)error="";
            data=fresh;Render();timer.Start();
        }catch(UnauthorizedAccessException){Disconnect();error="登录无效或缺少管理权限，请重新登录。";}
        catch(Exception ex){error=(change!=null?"请刷新核对操作结果。":"同步失败。")+(ex is ApplicationException?ex.Message:"请检查网络和网站状态。");}
        finally{busy=false;if(!closed)Gates();}
    }
    void Disconnect(){
        timer.Stop();data=null;api=null;error="";
        foreach(var v in new[]{jobs,vendors,groups,cases})v.Items.Clear();
        foreach(var l in new[]{detail,center,stats,duty,open})l.Text="";
        foreach(var t in new[]{jobQuery,groupQuery,factoryQuery})t.Clear();
        Gates();
    }
    void Save(object body,string msg=null){
        if(data==null||Editing)return;
        if(msg!=null&&MessageBox.Show(this,msg,"北极星",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
        error="";Read(body);
    }
    Form Dialog(string title,int height){
        var dialog=new Form{Text=title,Font=Font,ClientSize=new Size(540,height),
            BackColor=Color.White,FormBorderStyle=FormBorderStyle.FixedDialog,MinimizeBox=false,MaximizeBox=false,
            StartPosition=FormStartPosition.CenterParent,ShowInTaskbar=false};
        dialog.SuspendLayout();
        dialog.AutoScaleDimensions=new SizeF(96,96);dialog.AutoScaleMode=AutoScaleMode.Dpi;
        return dialog;
    }
    DialogResult Ask(Form f,string ok="保存设置"){
        int y=f.ClientSize.Height-58;
        if(f.CancelButton==null){
            B(f,ok,351,y,164,()=>f.DialogResult=DialogResult.OK,true);
            var cancelBtn=B(f,"取消",224,y,115,()=>f.DialogResult=DialogResult.Cancel);
            f.CancelButton=cancelBtn;
            f.ResumeLayout(true);
        }
        modal=true;
        try{return f.ShowDialog(this);}
        finally{modal=false;}
    }
    TextBox Field(Form f,string name,string value,int y,int length=24){
        L(f,name,22,y,140,31,10);var t=new TextBox{Text=value,MaxLength=length};
        Box(f,t,161,y,350);return t;
    }
    CheckBox Flag(Form f,string name,bool value,int y){
        var c=new CheckBox{Text=name,Checked=value};Box(f,c,24,y,482);return c;
    }
    ComboBox SelectOne(Form f,string name,string value,int y,IEnumerable<string> items){
        L(f,name,22,y,140,31,10);var t=new ComboBox();Box(f,t,161,y,350);
        t.Items.AddRange(items.Distinct().ToArray());t.SelectedItem=value;return t;
    }
    void SignIn(){
        if(api!=null){Disconnect();return;}
        using(var f=Dialog("登录网站",220)){
            var u=Field(f,"网站账号","",22,128);var pwd=Field(f,"密码","",69,256);pwd.UseSystemPasswordChar=true;
            L(f,"仅本次登录有效，不保存密码。",22,109,482,33,10);
            if(Ask(f,"登录")==DialogResult.OK&&u.Text.Trim()!=""&&pwd.Text!="")Read(null,new PurchaseApi(),u.Text.Trim(),pwd.Text);
            pwd.Clear();
        }
    }

    void Jobs(){
        if(data==null)return;
        var t=data.Get("today");
        stats.Text="今日通知  "+t.N("total")+"　　已送达  "+t.N("sent")+"　　待发送  "+t.N("waiting")+"　　待核对  "+t.N("review")+"　　发送异常  "+t.N("failed");
        Fill(jobs,"id",delegate{
            foreach(var j in data.Rows("jobs")){
                var item=j.Get("data");var group=PD.Destination(item);var s=j.S("state");
                int kind=new[]{"queued","reserved","submitted"}.Contains(s)?1:s=="review"?2:s=="confirmed"||s=="verified"?3:s=="located"?0:4;
                if(filter.SelectedIndex>0&&filter.SelectedIndex!=kind)continue;
                if(Match(group+item.S("ref")+item.S("kind")+item.S("text")+data.Get("vendors").S(item.S("vendor"))+j.S("ord"),jobQuery))
                    Add(jobs,j,PD.Stamp(j.N("created")),item.S("ref"),item.S("kind"),group,State(j),item.S("text").Replace("\n"," "));
            }
        });
        JobDetail();
    }
    void JobDetail(){
        Row j=Chosen(jobs);
        detail.Text=j==null?"选择通知查看正文及核对结果。":Lines(j.Get("data").S("text"))+"\r\n"+j.S("reason");
        cancel.Enabled=j.S("state")=="queued";confirm.Enabled=unsent.Enabled=j.S("state")=="review";
    }
    void Decide(string op,string label){
        var j=Chosen(jobs);if(j==null)return;
        Save(new{op,id=j.S("id")},label+"「"+j.Get("data").S("ref")+"」？请先核对实际消息。");
    }
    Row Routes{get{return data.Get("parallel").Get("routes");}}
    static bool On(Row row){return row.S("mode")=="all"||row.S("mode")=="sales";}
    void Factories(){
        if(data==null)return;
        Fill(vendors,"id",delegate{
            foreach(var entry in data.Get("vendors").OrderByDescending(k=>Routes.ContainsKey(k.Key)).ThenBy(k=>k.Value.ToString())){
                var row=Routes.Get(entry.Key);var name=entry.Value.ToString();
                if(!Match(name+row.S("group"),factoryQuery))continue;
                Add(vendors,new Row{{"id",entry.Key}},name,row==null?"未绑定":row.S("group")+(row.Yes("formal")?"":"（保留试发标记）"),
                    row==null?"—":row.Yes("inherit")?"通用":"独立",row==null?"—":row.S("pending")!=""?"等待 B 核实":On(row)?"已开启":"已暂停");
            }
        });
    }
    void EditFactory(){
        var r=Chosen(vendors);
        if(r==null){MessageBox.Show(this,"请先选择一家厂家。");return;}
        Factory(r.N("id"));
    }
    void Factory(long vendor){
        var key=vendor.ToString();var row=Routes.Get(key);var general=data.Get("parallel").Get("default");
        var recipe=row??general;string name=data.Get("vendors").S(key);
        using(var f=Dialog(vendor==0?"通用进货模板":name+" · 进货管理",535)){
            var group=Field(f,"企业微信群全名",row.S("group"),21);
            var active=Flag(f,"自动发送新进货通知",row==null||(row.S("pending")!=""?row.Yes("enableOnProof"):On(row)),65);
            var inherit=Flag(f,"沿用通用模板",vendor!=0&&(row==null||row.Yes("inherit")),101);
            if(vendor==0){group.Enabled=active.Enabled=inherit.Enabled=false;group.Text="所有沿用通用模板的厂家";}
            var note=Field(f,"进货备注",recipe.S("note"),148,8);
            var arrival=Field(f,"到货时间",recipe.S("arrival"),189,8);
            L(f,"预览　·　备注和到货时间合计最多 8 个字",24,230,480,31,10,true);
            var example=L(f,"",26,266,488,126,10);
            var tip=L(f,"",24,397,493,64,10);
            Action paint=delegate{
                bool use=inherit.Checked,old=vendor>0&&row!=null&&!row.Yes("formal")&&group.Text.Trim()==row.S("group");
                note.Enabled=arrival.Enabled=!use;
                string extra=String.Join("",new[]{use?general.S("note"):note.Text.Trim(),use?general.S("arrival"):arrival.Text.Trim()}
                    .Where(x=>x!="").Select(x=>"，"+x));
                example.Text="商品：刻度半斤\r\n颜色：红色\r\n进货：3件\r\n备注：送至百鑫"+extra+(old?"（测试2201，请勿备货）":"");
                tip.Text=vendor==0?"保存后将更新沿用通用模板的厂家。":old?"原绑定继续带试发标记。改填正式群名后，旧绑定将停止。":
                    "仅处理群聊核实并启用后的开单补货与单独进货。进货群不参与下班回复。";
            };
            group.TextChanged+=delegate{paint();};note.TextChanged+=delegate{paint();};
            arrival.TextChanged+=delegate{paint();};inherit.CheckedChanged+=delegate{paint();};paint();
            if(row.Yes("formal"))B(f,"解除绑定",23,477,129,()=>f.DialogResult=DialogResult.Abort);
            while(true){
                var decision=Ask(f);
                if(decision==DialogResult.Abort){
                    Save(new{op="bind30",vendor,group="",@base=data.N("base")},"解除「"+row.S("group")+"」绑定并恢复客户群值班规则？");return;
                }
                if(decision!=DialogResult.OK)return;
                var g=vendor==0?"":group.Text.Trim();
                if(vendor>0&&g==""||!inherit.Checked&&note.Text.Trim().Length+arrival.Text.Trim().Length>8){
                    MessageBox.Show(this,"请填写厂家群全名，备注和到货时间合计最多 8 个字。");continue;
                }
                string prompt=vendor==0?"更新所有沿用通用模板的厂家？":g!=row.S("group")&&row!=null?
                    "将「"+row.S("group")+"」替换为「"+g+"」？旧绑定立即停止。":null;
                Save(new{op="supplier31",@base=data.N("base"),vendor,group=g,enabled=active.Checked,inherit=inherit.Checked,
                    note=note.Text.Trim(),arrival=arrival.Text.Trim()},prompt);return;
            }
        }
    }
    IEnumerable<Row> DirectoryRows{get{return data.Get("discovery").Rows("groups");}}
    TextBox Notes35(Form f){
        var t=new TextBox{Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical,BackColor=Color.White};
        Box(f,t,22,65,495);t.Height=352;return t;
    }
    static string Bucket34(Row v){
        return "送达 "+v.S("sent")+"/"+v.S("total")+"　待发 "+v.S("waiting")+"　待核对 "+v.S("review")+
            "　未送达 "+v.S("failed")+"　送达率 "+(v.S("rate")==""?"—":v.S("rate")+"%");
    }
    void ShowWeek(){
        var w=data.Get("week34");if(w==null)return;
        using(var f=Dialog("近 7 天进货",491)){
            L(f,Bucket34(w.Get("summary")),22,12,494,45,10,true);
            var text=Notes35(f);
            var lines=new List<string>{"自动进货按通知条数统计，待发送不计入送达率。","正式群 "+w.Get("summary").S("formal")+" 条。",""};
            foreach(var d in w.Rows("days"))lines.Add(d.S("day")+"\r\n"+Bucket34(d));
            lines.Add("\r\n厂家明细请在进货管理中选择厂家，点击「发送记录」。");
            foreach(var r in w.Rows("vendors"))lines.Add(data.Get("vendors").S(r.S("vendor"))+"\r\n"+Bucket34(r));
            lines.Add("\r\n通知中心异常");
            foreach(var r in w.Rows("faults"))lines.Add(r.S("reason")+"　"+r.S("total")+" 次　待处理 "+r.S("pending"));
            text.Text=String.Join("\r\n",lines);Ask(f,"关闭");
        }
    }
    void Global35(){
        var a=data.Get("learning35");if(a==null)return;
        using(var f=Dialog("白天观察",230)){
            var on=Flag(f,"白天只记录客户群新文字，管理员可查看 7 天",a.Yes("enabled"),15);
            L(f,"员工识别使用「内部人员名单」（全局 "+Names(a,"staff").Length+" 人）。\r\n未列入的左侧发言按客户处理。",24,55,492,62,10);
            if(Ask(f)!=DialogResult.OK)return;
            Save(new{op="learning35",revision=a.N("revision"),enabled=on.Checked});
        }
    }
    static string[] Names(Row r,string k){
        return r!=null&&r.ContainsKey(k)&&r[k]!=null?((System.Collections.IEnumerable)r[k]).Cast<object>().Select(x=>x.ToString()).ToArray():new string[0];
    }
    async void Browse(bool learn){
        if(Editing||api==null)return;
        var g=Chosen(learn?groups:vendors);
        if(g==null||learn&&g.S("mode")!="客户群"){
            MessageBox.Show(this,learn?"请选择已核实的客户群。":"请先选择一家厂家。");return;
        }
        string title=learn?g.S("name"):data.Get("vendors").S(g.S("id"));
        long pos=0;
        var client=api;
        while(true){
            Row page;
            busy=true;Gates();
            try{
                object query=learn?(object)new{op="learnPage35",room=g.N("room"),before=pos}:new{op="deliveries34",vendor=g.N("id"),before=pos};
                page=await Task.Run(()=>client.Call(query));
                if(closed)return;
            }catch(UnauthorizedAccessException){Disconnect();error="请重新登录管理员账号。";return;}
            catch(Exception){error="未能查询，请刷新后重试。";return;}
            finally{busy=false;if(!closed)Gates();}
            using(var f=Dialog(title+" · 最近 7 天",491)){
                L(f,learn?"按观察时间倒序。问答为候选匹配，需人工核实。":"按自动通知展示，不含手动回放。",22,10,495,42,10,true);
                var text=Notes35(f);var lines=new List<string>();
                foreach(var row in page.Rows("rows")){
                    var t=row.Get("data");
                    if(learn){
                        lines.Add(PD.Stamp(row.N("at"))+"　"+row.S("kind")+"　"+row.S("sender")+"　"+row.S("state"));
                        if(row.S("question")!="")lines.Add("原话　"+row.S("asker")+"　"+Lines(row.S("question")));
                        lines.Add(Lines(row.S("body")));
                    }else{
                        lines.Add(PD.Stamp(row.N("created"))+"　"+PD.Destination(t)+"　"+State(row)+"　"+t.S("ref"));
                        lines.Add(Lines(t.S("text"))+"　"+row.S("reason"));
                    }
                    lines.Add("");
                }
                text.Text=lines.Count==0?"暂无记录":String.Join("\r\n",lines);
                pos=page.N("next");
                if(Ask(f,pos>0?"更早记录":"关闭")!=DialogResult.OK||pos<=0)return;
            }
        }
    }
    void ShowAudit(){
        var a=data.Get("assurance");
        var h=data.Get("device").Get("health33");
        using(var f=Dialog("进货对账与工位状态",483)){
            L(f,Connection,22,16,496,48,11,true);
            L(f,"B 运行 "+h.N("uptime")/60+" 分钟　　执行器重启 "+h.N("restarts")+" 次　　待上传回执 "+h.N("pending")+
                " 条\r\n进货扫描 "+PD.Stamp(data.Get("parallel").Get("pulse").N("at"))+"　　等待重查群名 "+a.N("retry")+" 条",22,66,496,65,10);
            int y=141;
            foreach(var day in a.Rows("reports").Take(2)){
                L(f,day.S("day")+"　进货对账　　更新于 "+PD.Stamp(day.N("at")),22,y,495,30,10,true);
                L(f,"应通知 "+day.S("total")+" 行，已送达 "+day.S("sent")+" 行，待发 "+day.S("waiting")+" 行，异常 "+day.S("failed")+
                    " 行\r\n疑似漏发 "+day.S("missing")+" 行，差异 "+day.S("mismatch")+" 行，重复 "+day.S("duplicate")+" 行",22,y+33,495,56,10);
                y+=104;
            }
            L(f,"每 3 分钟按 ERP 明细核对，合并通知按明细逐行统计。\r\n如有差异，请到异常处理核实。",22,350,495,64,10);
            Ask(f,"知道了");
        }
    }
    void Center(){
        var cfg=data.Get("center");var r=cfg.Get("rules");
        using(var f=Dialog("设置内部通知",418)){
            var options=new[]{"北极星通知中心",cfg.S("group")}.Concat(DirectoryRows.Where(g=>g.S("mode")=="客户群").Select(g=>g.S("name")));
            var group=SelectOne(f,"内部工作群",cfg.S("group"),24,options);
            var sent=Flag(f,"进货通知已发送",r.Yes("sent"),76);
            var posted=Flag(f,"新进货已入库",r.Yes("posted"),116);
            var issue=Flag(f,"异常与待核对提醒",r.Yes("issue"),156);
            var daily=Flag(f,"每天 09:00 汇总前一天的进货对账",data.Get("assurance").Yes("daily"),196);
            var style=SelectOne(f,"通知模板",r.S("style"),243,new[]{"厂家优先","商品优先"});
            L(f,"此群也会接收值班跟进提醒，不参与下班回复。",24,288,480,42,10);
            if(Ask(f)!=DialogResult.OK)return;
            Save(new{op="center23",revision=r.N("revision"),group=group.Text,sent=sent.Checked,posted=posted.Checked,issue=issue.Checked,daily=daily.Checked,style=style.Text},
                group.Text==cfg.S("group")?null:"请确认「"+group.Text+"」是内部工作群，允许接收厂家、商品及客户跟进信息。原内部群将停止接收。");
        }
    }

    void Groups(){
        if(data==null)return;
        var shift=data.Get("duty");var ids=Join(shift.Get("config"),"rooms",",").Split(',');
        Fill(groups,"room",delegate{
            foreach(var g in DirectoryRows.Where(i=>Match(i.S("name"),groupQuery))){
                bool watch=g.Yes("duty")||g.N("room")<4&&ids.Contains(g.S("room"));
                var s=shift.Get("rows").Get(g.S("room")).S("state");
                Add(groups,g,g.S("name"),g.S("mode"),watch?"按时段值班":"不回复",g.Yes("unread")?"有未读":s!=""?s:g.S("status"));
            }
        });
    }
    void Shift(){
        var d=data.Get("duty");var c=d.Get("config");
        using(var f=Dialog("值班设置",507)){
            var enabled=Flag(f,"开启每日下班值班",c.Yes("enabled"),17);
            var start=Field(f,"开始时间",c.S("start"),61,5);var end=Field(f,"结束时间",c.S("end"),101,5);
            var skip=Field(f,"停班日期",Join(c,"skip"),141,1024);
            L(f,"日期示例  2027-01-01，多个日期用逗号分隔。",24,180,480,29,10);
            var style=SelectOne(f,"回复话术",c.S("style")=="short"?"简短":"标准",219,new[]{"标准","简短"});
            var sample=L(f,"",24,262,490,175,10);
            Action paint=delegate{
                var t=d.Get("templates").Get(style.Text=="简短"?"short":"standard");
                sample.Text="晚上　"+t.S("night")+"\r\n凌晨　"+t.S("dawn")+"\r\n早上　"+t.S("morning");
            };
            style.SelectedIndexChanged+=delegate{paint();};paint();
            if(Ask(f)!=DialogResult.OK)return;
            Save(new{op="dutySave",revision=c.N("revision"),enabled=enabled.Checked,start=start.Text.Trim(),end=end.Text.Trim(),
                rooms=c["rooms"],style=style.Text=="简短"?"short":"standard",skip=skip.Text.Split(new[]{',','，',' '},StringSplitOptions.RemoveEmptyEntries)});
        }
    }
    void Staff(){
        // One global list of internal staff and admins for daytime observation and night duty.
        var a=data.Get("learning35");
        if(a==null){MessageBox.Show(this,"网站尚未升级，暂时无法管理内部人员名单。");return;}
        var saved=Names(a,"staff");
        using(var f=Dialog("内部人员名单 · 全局 "+saved.Length+" 人",488)){
            L(f,"白天观察与下班值班共用这一份名单，无需逐群设置。\r\n名单内昵称的发言视为员工接手；未列入的左侧发言按客户处理。",24,12,492,58,10);
            var list=new ListBox{SelectionMode=SelectionMode.MultiExtended,IntegralHeight=false};
            list.Items.AddRange(saved);
            Box(f,list,24,76,490);list.Height=190;
            B(f,"删除所选",24,274,140,delegate{foreach(var x in list.SelectedItems.Cast<object>().ToArray())list.Items.Remove(x);});
            L(f,"新增昵称（每行一个，可一次粘贴多人）",24,318,492,28,10);
            var add=new TextBox{Multiline=true,AcceptsReturn=true,ScrollBars=ScrollBars.Vertical};
            Box(f,add,24,348,490);add.Height=70;
            if(Ask(f)!=DialogResult.OK)return;
            var kept=list.Items.Cast<object>().Select(x=>x.ToString()).ToArray();
            var remove=saved.Where(x=>!kept.Contains(x)).ToArray();
            var adds=add.Lines.Select(x=>x.Trim()).Where(x=>x!=""&&!kept.Contains(x)).Distinct().ToArray();
            if(remove.Length+adds.Length==0)return;
            Save(new{op="staff35",revision=a.N("revision"),add=adds,remove=remove},
                remove.Length>0?"从全局名单删除 "+remove.Length+" 人？删除后其发言按客户处理。":null);
        }
    }
    void CaseVendor(){
        var id=Chosen(cases).N("vendor");
        if(id>0&&data.Get("vendors").ContainsKey(id.ToString()))Factory(id);else Visit(1);
    }
    void Resolve(string state){
        var row=Chosen(cases);
        if(row.S("state")!="待处理"){MessageBox.Show(this,"请先选择待处理的异常。");return;}
        if(row.S("jobState")=="review"){filter.SelectedIndex=2;Visit(0);return;}
        Save(new{op="caseAction",id=row.S("id"),revision=row.N("revision"),state},"标记为"+state+"？不会重新发送消息。");
    }
    void Render(){
        Jobs();Factories();Groups();
        var c=data.Get("center");var r=c.Get("rules");var d=data.Get("duty");var cfg=d.Get("config");
        var types=new[]{r.Yes("sent")?"进货通知已发送":"",r.Yes("posted")?"新进货已入库":"",r.Yes("issue")?"异常与待核对提醒":""}.Where(s=>s!="");
        center.Text="接收群　　　"+c.S("group")+"\r\n\r\n通知内容　　"+(types.Any()?String.Join("、",types):"未开启")+
            "\r\n\r\n通知模板　　"+r.S("style")+"\r\n\r\n进货日报　　"+(data.Get("assurance").Yes("daily")?"每日 09:00 汇总昨日进货":"已关闭")+
            "\r\n\r\n内部工作群接收待跟进提醒，不参与下班回复。";
        var scan=data.Get("discovery").Get("scan");
        var nav=scan.Get("nav");
        duty.Text=(cfg.Yes("enabled")?"已开启":"已关闭")+"　"+cfg.S("start")+" 至 "+cfg.S("end")+"　·　"+d.N("wait")+" 秒无人接手，先提醒内部群再回复，每群每晚最多一次。\r\n上次扫描　"+PD.Stamp(scan.N("at"))+"　未读 "+scan.N("dots")+"　直达 "+nav.N("direct")+"　暂缓 "+nav.N("paused");
        open.Text="待处理 "+c.N("openCount")+" 项　·　核实后再标记，操作不会触发补发。";
        Fill(cases,"id",delegate{
            foreach(var row in c.Rows("cases"))
                Add(cases,row,PD.Stamp(row.N("created")),row.S("ref"),data.Get("vendors").S(row.S("vendor")),row.S("title"),row.S("reason"),row.S("state"));
        });
    }
    internal static int Check(bool capture){
        using(var ui=new PurchaseDesk()){
            ui.Opacity=0;ui.ShowInTaskbar=false;ui.Show();
            for(int i=0;i<ui.PageCount;i++){ui.Visit(i);Application.DoEvents();}
            if(ui.PageCount!=5||!ui.SafeExample||ui.tabs.Enabled||ui.pause.Enabled)return 41;
            var text="商品：刻度半斤\n颜色：红色\n进货：3件\n备注：送至百鑫（测试2201，请勿备货）";
            var item=new Row{{"text",text},{"vendor",5},{"receipt_id",20},{"room",2},{"kind","进货"}};
            var plan=new Row{{"parts",new[]{item}},{"token","offline"}};
            if(PD.CheckPlan(plan,new Row{{"group",PD.Groups[1]}},5,new[]{20})!=Lines(text))return 42;
            try{PD.CheckPlan(plan,new Row{{"group",PD.Groups[0]}},5,new[]{20});return 43;}catch(InvalidDataException){}
            var reminder="值班待跟进，"+new string('星',24)+"有新消息，编号2210";
            var issue="进货异常：未找到厂家\n商品：刻度半斤\n说明：请查看异常记录\n编号2251请核对";
            var posted="进货通知已发送\n厂家：示例厂家，送至百鑫\n商品：刻度半斤红色3件\n编号2207原单2206 16:25";
            string daily="进货日报 2026-12-22\n已送达8行，待发1行，异常0行\n漏发1行，差异0行，重复0行\n编号2247，详见通知中心";
            foreach(var card in new[]{issue,posted,reminder,daily,daily.Replace("日报","核对提醒")})
                if(!PurchaseFormat.CenterCard(card,4)||!PurchaseFormat.CenterCard(card,18)||
                    PurchaseFormat.CenterCard(card,2)||PurchaseFormat.ForRoom(card,5))return 44;
            if(PurchaseFormat.CenterCard(text,4))return 45;
            ui.DisposeDesk();return 0;
        }
    }
}
