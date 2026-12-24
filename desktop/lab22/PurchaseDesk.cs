using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Diagnostics;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Collections.Generic;
using Row=System.Collections.Generic.Dictionary<string,object>;
using PD=PurchaseData;

sealed partial class PurchaseDesk:Form {
    static readonly Color Ink=Color.FromArgb(21,54,69), Teal=Color.FromArgb(0,111,104), Bg=Color.FromArgb(240,245,246),
        Pale=Color.FromArgb(224,242,240), Muted=Color.FromArgb(79,104,117);
    const string Standard="商品：{商品}\r\n颜色：{颜色}\r\n进货：{进货量}\r\n备注：送至{仓库}";
    static string Lines(string text){return text.Replace("\r\n","\n").Replace("\n","\r\n");}
    static readonly string[] Modes={"off","observe","sales","all"};
    static readonly Dictionary<string,string> States=new Dictionary<string,string>{
        {"located","定位成功"},{"lookup_failed","定位失败"},{"queued","等待发送"},{"reserved","核对输入"},{"submitted","提交待回读"},{"confirmed","B 已回读"},
        {"review","需要核对"},{"verified","人工已核实"},{"unsent","确认未发"},{"cancelled","已取消"},{"expired","已过期"},{"skipped","仅记录"}};
    static string State(Row row){string s=row.S("state");return States.ContainsKey(s)?States[s]:"未知";}
    static readonly string Lab=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Polaris-B\Lab19");
    static bool IsB {get{return Environment.MachineName.Equals("HVV",StringComparison.OrdinalIgnoreCase)&&Environment.UserName=="94558";}}
    internal static bool ManagerOpen() {
        try {using(var m=System.Threading.Mutex.OpenExisting(@"Local\PolarisLab16"))return true;}
        catch(System.Threading.WaitHandleCannotBeOpenedException){return false;}
        catch(UnauthorizedAccessException){return true;}
    }
    readonly Action blockReader;
    readonly Panel work=new Panel();
    readonly TabControl tabs=new TabControl();
    readonly ComboBox vendors=new ComboBox(),groups=new ComboBox(),mode=new ComboBox(),mark=new ComboBox();
    readonly TextBox pattern=new TextBox(),note=new TextBox(),arrival=new TextBox(),future=new TextBox(),preview=new TextBox();
    readonly TextBox supplierName=new TextBox();
    Button bindSupplier,unbindSupplier;
    Label supplierStatus;
    bool supplierDirty;
    readonly CheckBox inherit=new CheckBox();
    readonly ListView items=new ListView(),jobs=new ListView(),report=new ListView();
    readonly DateTimePicker date=new DateTimePicker();
    readonly Button login,refresh,pause,simulate,replay,prove,save,cancel,review;
    readonly Label line,tip,route,proof,metrics;
    readonly CheckBox sent=new CheckBox(),posted=new CheckBox(),issue=new CheckBox();
    readonly ComboBox style=new ComboBox();
    Label centerExample,trialStatus;
    Button saveCenter,trial,stopTrial;
    bool centerDirty;
    long rulesVersion;
    Row Center {get{return data.Get("center");}}
    bool TrialActive {get{return Center.Get("trial").S("ref")!="";}}
    readonly Timer tick=new Timer();
    readonly List<int> keys=new List<int>();
    bool online,busy,binding,dirty,proven;
    int selected=-1;
    int Vendor { get{return selected<0?0:keys[selected];} }
    PurchaseApi api;
    Row data,plan;
    int[] planned;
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
    internal PurchaseDesk(Action block=null) {
        blockReader=block;
        SuspendLayout();
        Text="北极星  ·  通知中心";Font=new Font("Microsoft YaHei UI",10);BackColor=Bg;ForeColor=Ink;
        AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;
        StartPosition=FormStartPosition.CenterScreen;FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
        AutoScroll=true;
        ClientSize=new Size(978,670);
        var head=new Panel{BackColor=Ink,Bounds=new Rectangle(0,0,978,78)};Controls.Add(head);
        L(head,"通知中心",21,3,144,42,17,true).ForeColor=Color.White;
        L(head,"正式绑定与测试分开   /   进货群不值班",158,9,388,32,10).ForeColor=Color.FromArgb(143,222,213);
        line=L(head,"",23,41,631,29,10);line.ForeColor=Color.White;
#if PREVIEW
        L(head,"本机演练",683,21,120,35,10,true).ForeColor=Color.White;
#else
        B(head,"网站后台 ↗",686,21,118,delegate{try{Process.Start("https://ai.513sjbz.com/admin/polaris#purchase");}catch{Tell("请用浏览器打开网站后台。",true);}});
#endif
        login=B(head,"登录网站账号",815,21,139,SignIn,true);
        work.Bounds=new Rectangle(20,86,938,537);Controls.Add(work);
        L(work,"供应商",3,4,66,38,10,true);Box(work,vendors,74,10,188);
        route=L(work,"",275,3,370,40,10,true);
        refresh=B(work,"刷新数据",656,6,116,()=>Run(()=>LoadAll()));
        pause=B(work,"队列状态",782,6,152,SwitchQueue);
        tabs.Bounds=new Rectangle(0,53,938,481);tabs.ItemSize=new Size(91,38);tabs.SizeMode=TabSizeMode.Fixed;
        work.Controls.Add(tabs);
        var compare=Tab("进货对照");
        L(compare,"勾选明细查看通知。预览不会发送，只有确认回放后才会进入测试群。",17,8,870,36,10);
        items.CheckBoxes=true;
        Table(compare,items,48,113,"款号|商品|颜色|数量|仓库|来源|入库时间|状态",116,120,79,91,104,104,157,100);
        L(compare,"通知预览",17,165,190,33,11,true);
        preview.Multiline=true;preview.ReadOnly=true;preview.BorderStyle=BorderStyle.None;preview.ScrollBars=ScrollBars.Vertical;
        preview.BackColor=Bg;preview.ForeColor=Ink;preview.Bounds=new Rectangle(18,201,892,168);compare.Controls.Add(preview);
        simulate=B(compare,"预览所选明细",592,383,148,()=>Run(Preview));
        replay=B(compare,"确认回放到群",751,383,160,Replay,true);
        L(compare,"一条明细对应一条通知。已登记的明细不能再次回放。",18,381,555,39,9.5f);
        var edit=Tab("群与模板");
        L(edit,"试发群全名",19,14,178,32,10,true);Box(edit,groups,19,51,257);groups.Items.AddRange(PD.Groups);
        L(edit,"新进货处理方式",307,14,245,32,10,true);Box(edit,mode,307,51,254);
        mode.Items.AddRange(new string[]{"关闭自动跟踪","只记录，不发送","仅开单补货","开单补货及单独进货"});
        L(edit,"正式群名备忘（不发送）",590,14,290,32,10,true);Box(edit,future,590,51,314);future.MaxLength=60;
        L(edit,"通知模板",19,97,140,32,10,true);
        inherit.Text="沿用通用模板";inherit.Bounds=new Rectangle(170,98,210,31);edit.Controls.Add(inherit);
        pattern.Multiline=true;pattern.AcceptsReturn=true;pattern.MaxLength=128;
        pattern.ScrollBars=ScrollBars.Vertical;pattern.Bounds=new Rectangle(19,134,540,98);edit.Controls.Add(pattern);
        B(edit,"恢复四行格式",407,94,152,delegate{if(online&&!inherit.Checked)pattern.Text=Standard;else Tell("请登录并取消沿用通用模板后再编辑。");});
        L(edit,"进货备注",590,97,120,32,10,true);Box(edit,note,590,140,144);note.MaxLength=10;
        L(edit,"到货时间",754,97,120,32,10,true);Box(edit,arrival,754,140,150);arrival.MaxLength=10;
        L(edit,"用整件数，零散进货保留原数量和单位。\r\n试发时在备注末尾加测试编号和请勿备货。",590,174,334,62,9);
        proof=L(edit,"",19,241,886,118,10,true);proof.BackColor=Bg;proof.Padding=new Padding(10,0,10,0);
        L(edit,"保存将同步到网站。可在网站设置通用模板和群权限。",19,369,568,44,10);
        prove=B(edit,"预览模板",592,373,148,()=>Run(()=>Recipe(false)));
        save=B(edit,"保存到网站",751,373,155,SaveRule,true);
        var history=Tab("通知记录");
        L(history,"全部厂家最近 100 条通知。B 已回读表示在指定群看到了本机发出的气泡。",17,10,870,34,10);
        Table(history,jobs,54,305,"编号|目标群|状态|通知内容|更新时间",68,148,110,414,132);
        cancel=B(history,"取消所选待发",749,379,162,CancelJob);
        L(history,"待核对时，请先到原群核对编号和正文。",17,375,370,41,10);
        verifySent=B(history,"已核实发出",412,379,150,()=>CheckDelivery(true));
        verifyUnsent=B(history,"已核实未发",577,379,152,()=>CheckDelivery(false));
        var daily=Tab("测试日报");
        date.Format=DateTimePickerFormat.Custom;date.CustomFormat="yyyy-MM-dd";date.Value=DateTime.UtcNow.AddHours(8);Box(daily,date,17,16,152);
        metrics=L(daily,"",184,9,724,40,10,true);
        Table(daily,report,58,295,"来源|方式|款号|颜色|数量|目标群|结果|核对|耗时",99,66,85,82,76,142,111,132,76);
        L(daily,"选一条进货明细，核对群里的实际内容后再标注。",17,367,503,51,10);
        Box(daily,mark,538,379,182);
        review=B(daily,"保存核对结果",731,374,179,Mark,true);
        BuildCenter();
        BuildTools();BuildDuty();Build25();
        var suppliers=Tab("正式绑定");
        L(suppliers,"正式进货群",20,19,375,36,13,true);
        supplierStatus=L(suppliers,"",20,66,883,42,11,true);
        L(suppliers,"选择上方供应商，填写企业微信群全名。保存会替换这家厂商原来的绑定。",20,118,880,36,10);
        Box(suppliers,supplierName,20,165,484);supplierName.MaxLength=24;
        bindSupplier=B(suppliers,"保存并自动启用",520,159,194,()=>Run(()=>SupplierChange(false)),true);
        unbindSupplier=B(suppliers,"解除绑定",725,159,166,()=>Run(()=>SupplierChange(true)));
        supplierName.TextChanged+=delegate{if(!binding){supplierDirty=true;Gates();}};
        L(suppliers,"B 搜索确认后，开单补货和单独进货自动发送，确认前的进货请人工处理。\r\n按商品、颜色、进货、备注四行发送，不附编号或测试字样。进货群不参与下班回复。\r\n如长时间等待，请核对群名、B 是否已入群和队列状态。解除绑定后恢复客户群规则。",20,229,880,129,10);
        tip=L(this,"",22,626,IsB?772:934,34,9.5f);
#if !UNIFIED
        if(IsB)B(this,"启动 B 进货",815,625,139,OpenWorker);
#endif
        vendors.SelectedIndexChanged+=ChangedVendor;
        items.ItemCheck+=Checking;
        jobs.SelectedIndexChanged+=delegate{Gates();};
        report.SelectedIndexChanged+=delegate{
            if(report.SelectedItems.Count==1)mark.SelectedItem=((Row)report.SelectedItems[0].Tag).S("mark");
            Gates();
        };
        foreach(var c in new Control[]{pattern,note,arrival,future,groups,mode})c.TextChanged+=Edited;
        inherit.CheckedChanged+=Inherit;
        date.ValueChanged+=delegate{if(online&&!binding)Run(Report);};
        tabs.SelectedIndexChanged+=delegate{
            if(binding || !online || busy)return;
            if(tabs.SelectedIndex==3)Run(Report);
            if(tabs.SelectedIndex==2||tabs.SelectedIndex>=4)Run(UpdateState);
        };
        FormClosing+=(s,e)=>{if((supplierDirty||dirty||centerDirty||dutyDirty||changed25)&&e.CloseReason==CloseReason.UserClosing&&!Confirm("放弃未保存的更改？"))e.Cancel=true;};
        tick.Interval=12000;tick.Tick+=delegate{
            if(online&&!busy&&Visible&&WindowState!=FormWindowState.Minimized&&!dirty&&plan==null&&(tabs.SelectedIndex==2||tabs.SelectedIndex==3||tabs.SelectedIndex>=4))Run(tabs.SelectedIndex==3?(Func<Task>)Report:UpdateState);
        };
        FormClosed+=delegate{tick.Dispose();api=null;};
        ResumeLayout(true);
        var size=Screen.FromControl(this).WorkingArea.Size;
        if(Height>size.Height || Width>size.Width){
            Size=new Size(Math.Min(Width+SystemInformation.VerticalScrollBarWidth,size.Width),Math.Min(Height,size.Height));
        }
        Offline();
        Shown+=delegate{
            foreach(var v in new[]{items,jobs,report,cases}){
                int[] ratios=(int[])v.Tag;
                int w=v.Width-SystemInformation.VerticalScrollBarWidth-6;
                for(int i=0;i<ratios.Length;i++)v.Columns[i].Width=w*ratios[i]/ratios.Sum();
            }
            manualInfo.Bounds=new Rectangle(cases.Left,manualInfo.Top,cases.Width,manualStop.Top-manualInfo.Top-24);
            caseInfo.Bounds=new Rectangle(cases.Left,caseInfo.Top,cases.Width,fix.Top-caseInfo.Top-14);
            preview.Height=simulate.Top-preview.Top-10;
            proof.Height=prove.Top-proof.Top-10;
            pattern.Height=proof.Top-pattern.Top-10;
            if(!online)Example();
            tick.Start();
        };
    }

    bool Confirm(string s){
        return MessageBox.Show(this,s,"北极星 · 通知中心",MessageBoxButtons.OKCancel,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)==DialogResult.OK;
    }
    void Tell(string s,bool error=false){tip.ForeColor=error?Color.Firebrick:Teal;tip.Text=s;}
    void InvalidatePlan(){
        planned=null;plan=null;preview.Text="勾选进货明细后，点击「预览所选明细」。";
        replay.Enabled=false;
    }
    void Gates(){
#if PREVIEW
        login.Text="离线测试版";login.Enabled=false;
#else
        login.Enabled=!busy;
#endif
        replay.Text=online?"确认回放到群":"离线预览中";
        refresh.Enabled=online;
        pause.Enabled=online&&!TrialActive;
        bool can=online&&!TrialActive&&Center!=null;
        ToolGates(can);DutyGates();Gates25();
        foreach(var control in new Control[]{sent,posted,issue,style})control.Enabled=can;
        saveCenter.Enabled=can&&centerDirty;
        trial.Enabled=can&&!dirty&&!centerDirty&&sent.Checked&&Vendor>0&&
            (Rule.S("mode")=="sales"||Rule.S("mode")=="all");
        stopTrial.Enabled=online&&TrialActive;
        foreach(var c in new Control[]{groups,mode,future,inherit,prove,date,mark})c.Enabled=online;
        pattern.ReadOnly=note.ReadOnly=arrival.ReadOnly=!online||inherit.Checked;
        bool formal=Rule.Yes("formal");
        supplierName.Enabled=online&&Vendor>0;
        bindSupplier.Enabled=online&&Vendor>0&&!dirty&&supplierName.Text.Trim().Length>=2;
        unbindSupplier.Enabled=online&&!dirty&&formal;
        if(formal){
            trial.Enabled=false;
            foreach(var c in new Control[]{groups,mode,future,inherit,prove})c.Enabled=false;
            pattern.ReadOnly=note.ReadOnly=arrival.ReadOnly=true;
        }
        simulate.Enabled=Vendor>0 && !dirty && !formal;
        replay.Enabled=online && plan!=null && !data.Yes("paused") && PD.Online(data) && !dirty;
        save.Enabled=online && dirty && proven && !formal;
        cancel.Enabled=online&&jobs.SelectedItems.Count==1&&((Row)jobs.SelectedItems[0].Tag).S("state")=="queued";
        verifySent.Enabled=verifyUnsent.Enabled=online&&jobs.SelectedItems.Count==1&&((Row)jobs.SelectedItems[0].Tag).S("state")=="review";
        review.Enabled=online&&report.SelectedItems.Count==1;
    }
    async void Run(Func<Task> action){
        if(busy)return;
        busy=true;work.Enabled=false;login.Enabled=false;
        try{await action();}
        catch(UnauthorizedAccessException){
            if(!IsDisposed){Offline();Tell("请使用有北极星管理权限的网站账号登录，或重新登录已过期的会话。",true);}
        }catch(Exception ex){
            if(!IsDisposed){
                InvalidatePlan();proven=false;
                Tell(ex is ApplicationException?ex.Message:"未能确认结果。请检查网络并刷新通知记录，勿重复提交。",true);
            }
        }finally{
            busy=false;
            if(!IsDisposed){work.Enabled=true;Gates();}
        }
    }
    async Task<Row> Query(object body=null){
        var connection=api;
        var result=await Task.Run(()=>connection.Call(body));
        if(IsDisposed||connection!=api)throw new OperationCanceledException();
        return result;
    }
    void SignIn(){
        if(online){
            if(!(supplierDirty||dirty||centerDirty||dutyDirty||changed25)||Confirm("退出登录将放弃未保存的修改。确定退出？"))Offline();
            return;
        }
        string name,pass;
        using(var form=new Form{AutoScaleDimensions=new SizeF(96,96),AutoScaleMode=AutoScaleMode.Dpi,Text="登录网站账号",BackColor=Color.White,ClientSize=new Size(394,275),Font=Font,
            FormBorderStyle=FormBorderStyle.FixedDialog,MinimizeBox=false,MaximizeBox=false,StartPosition=FormStartPosition.CenterParent}){
            L(form,"网站管理员登录",21,10,352,40,13,true);
            L(form,"ai.513sjbz.com   ·   仅本次窗口使用，不保存密码",22,49,362,29,9);
            L(form,"账号",23,88,60,32,10);L(form,"密码",23,133,60,32,10);
            var u=new TextBox();var pw=new TextBox{UseSystemPasswordChar=true};
            Box(form,u,87,92,281);Box(form,pw,87,137,281);
            form.CancelButton=B(form,"取消",122,208,108,()=>form.DialogResult=DialogResult.Cancel);
            form.AcceptButton=B(form,"登录",243,208,125,()=>form.DialogResult=DialogResult.OK,true);
            if(form.ShowDialog(this)!=DialogResult.OK || u.Text.Trim()=="" || pw.Text=="")return;
            name=u.Text.Trim();pass=pw.Text;pw.Clear();
        }
        Run(async delegate{
            Tell("正在验证网站权限…");
            var connection=new PurchaseApi();
            var snapshot=await Task.Run(()=>connection.Login(name,pass));
            if(IsDisposed)return;
            api=connection;online=true;login.Text="退出登录";
            Install(snapshot,7);
            Tell("已连接网站。进货对照仅显示所选厂家，记录和日报包含全部厂家。");
            if(tabs.SelectedIndex==3)await Report();else await Samples();
        });
    }
    void Offline(){
        api=null;online=false;login.Text="登录网站账号";dirty=false;
        items.Items.Clear();jobs.Items.Clear();report.Items.Clear();mark.Items.Clear();mark.Text="";
        metrics.Text="登录后查看真实进货日报。";
        var cfg=new Row{{"template",Standard},{"arrival",""},{"note",""}};
        var rule=new Row(cfg){{"name","鑫创艺"},{"group",PD.Groups[1]},{"mode","all"}};
        Install(new Row{{"paused",true},{"vendors",new Row{{"7","鑫创艺"}}},
            {"parallel",new Row{{"default",cfg},{"routes",new Row{{"7",rule}}}}}},7);
        foreach(string code in new[]{"SJ1098","SJ1097"}){
            string color=code=="SJ1098"?"黄色":"红色";
            Add(items,new Row{{"color",color},{"code",code}},code,"岩味半斤",color,"20套","百鑫仓库","开单补货","12-20 16:59:28","离线样例").Checked=true;
        }
        Example();
        Tell("仅供本地查看。登录网站后可修改设置、核对真实入库、查看 B 的回执。");
        Gates();
    }
    void Example(){
        string body=String.Join("\r\n\r\n",items.CheckedItems.Cast<ListViewItem>().Select(i=>
            "商品：岩味半斤\r\n颜色："+((Row)i.Tag).S("color")+"\r\n进货：1件\r\n备注：送至百鑫"));
        preview.Text=body==""?"请选择样例。":body;
    }
    void Install(Row snapshot,int keep){
        var v=snapshot.Get("vendors");var cfg=snapshot.Get("parallel");var rules=cfg.Get("routes");
        if(v==null||rules==null||cfg.Get("default")==null)throw new InvalidDataException();
        binding=true;
        try{
            data=snapshot;dirty=proven=false;
            keys.Clear();vendors.Items.Clear();selected=-1;
            foreach(var k in v.Keys.OrderByDescending(k=>rules.ContainsKey(k)).ThenBy(k=>v.S(k))){
                keys.Add(Int32.Parse(k));vendors.Items.Add(v.S(k)+"   ·   "+k);
            }
            selected=keys.Count==0?-1:Math.Max(0,keys.IndexOf(keep));vendors.SelectedIndex=selected;
            mark.Items.Clear();
            if(cfg.ContainsKey("marks"))foreach(var item in (System.Collections.IEnumerable)cfg["marks"])mark.Items.Add(item);
            PaintRoute();centerDirty=dutyDirty=changed25=false;PaintStatus();
            items.Items.Clear();InvalidatePlan();
        }finally{binding=false;}
    }
    Row Rule {get{return data.Get("parallel").Get("routes").Get(Vendor.ToString());}}
    void FillRecipe(Row recipe){
        pattern.Text=Lines(recipe.S("template"));note.Text=recipe.S("note");arrival.Text=recipe.S("arrival");
    }
    async Task SupplierChange(bool remove){
        int vendor=Vendor;
        if(!online||vendor<=0||dirty)return;
        if(remove&&!Confirm("解除「"+Rule.S("group")+"」的正式绑定？后续新进货将停止发送，该群恢复客户群规则。"))return;
        string name=remove?"":supplierName.Text.Trim();
        if(!remove&&name.Length<2)return;
        await Query(new{op="bind30",vendor,group=name,@base=data.N("base")});
        await LoadAll(false);
        Tell(remove?"已解除绑定。":"已保存。请查看正式绑定状态，核实前的进货请人工处理。");
    }
    void PaintSupplier(){
        var r=Rule;
        supplierStatus.Text=!online?"登录网站账号后可设置正式群。":vendors.Text+"　/　"+(r.Yes("formal")?
            r.S("group")+(r.S("pending")!=""?"　等待 B 核实":"　正式通知已启用"):"尚未绑定正式群");
        if(r.Yes("formal"))route.Text=r.S("group")+(r.S("pending")!=""?"　待核实":"　正式进货");
    }
    void PaintRoute(){
        var rule=Rule;var cfg=data.Get("parallel");
        supplierName.Text=rule.Yes("formal")?rule.S("group"):"";supplierDirty=false;
        groups.SelectedIndex=Array.IndexOf(PD.Groups,rule.S("group"));
        mode.SelectedIndex=Math.Max(0,Array.IndexOf(Modes,rule.S("mode")));
        inherit.Checked=rule==null||rule.Yes("inherit");future.Text=rule.S("future");
        FillRecipe(inherit.Checked?cfg.Get("default"):rule);
        route.Text=rule==null?"尚未绑定，请进入群与模板":groups.Text+"    /    "+mode.Text;
        PaintSupplier();
        proof.Text=rule.Yes("formal")?"已设置正式进货群。采用标准四行模板。改绑或停用请到「正式绑定」。":online?"先预览模板，再保存修改。示例使用刻度半斤红色 3 件。":"商品：刻度半斤\r\n颜色：红色\r\n进货：3件\r\n备注：送至百鑫";
        dirty=proven=false;
    }
    void PaintStatus(){
        PaintSupplier();PaintCenter();PaintTools();PaintDuty();Paint25();
        if(!online){line.Text="离线样例   ·   仅供预览，未连接队列";pause.Text="未连接";return;}
        bool paused=data.Yes("paused");var pulse=data.Get("parallel").Get("pulse");
        string scan=pulse.Yes("ok")&&data.N("now")-pulse.N("at")<65?"跟踪正常":"等待扫描";
        line.Text=(PD.Online(data)?"B 在线":"B 未就绪")+"    /    "+(TrialActive?"单批联调中":paused?"发送已暂停":"发送开启")+"    /    "+scan+"    /    "+PD.Stamp(data.N("now"));
        pause.Text=paused?"恢复发送队列":"暂停发送队列";
        string sel=jobs.SelectedItems.Count>0?((Row)jobs.SelectedItems[0].Tag).S("id"):"";
        jobs.BeginUpdate();jobs.Items.Clear();
        foreach(var j in data.Rows("jobs")){
            var msg=j.Get("data");var item=Add(jobs,j,msg.S("ref"),PD.Destination(msg),State(j),msg.S("text").Replace("\n","  "),PD.Stamp(j.N("updated")));
            if(sel!=""&&sel==j.S("id"))item.Selected=true;
            item.ToolTipText=msg.S("text")+"\n"+j.S("reason");
        }
        jobs.ShowItemToolTips=true;jobs.EndUpdate();
    }
    void ChangedVendor(object sender,EventArgs e){
        if(binding||vendors.SelectedIndex<0)return;
        binding=true;
        try{
            if((dirty||supplierDirty)&&!Confirm("放弃未保存的修改并切换厂家？")){vendors.SelectedIndex=selected;return;}
            selected=vendors.SelectedIndex;PaintRoute();InvalidatePlan();items.Items.Clear();
        }finally{binding=false;}
        Gates();if(online)Run(Samples);
    }
    void Edited(object sender,EventArgs e){
        if(binding||!online)return;
        dirty=true;proven=false;InvalidatePlan();proof.Text="设置已修改，预览后可保存。";Gates();
    }
    void Inherit(object sender,EventArgs e){
        if(binding||!online)return;
        if(inherit.Checked)FillRecipe(data.Get("parallel").Get("default"));
        Edited(sender,e);
    }
    void Checking(object sender,ItemCheckEventArgs e){
        var row=(Row)items.Items[e.Index].Tag;
        if(e.NewValue==CheckState.Checked&&(row.Yes("used")||row.S("issue")!=""||items.CheckedItems.Count>=10)){
            e.NewValue=CheckState.Unchecked;Tell("仅可选择 1 至 10 条未登记且资料完整的进货。",true);return;
        }
        if(!online && IsHandleCreated)BeginInvoke(new Action(()=>{if(!online&&!IsDisposed)Example();}));
        InvalidatePlan();
    }
    async Task Samples(){
        InvalidatePlan();items.Items.Clear();if(Vendor<=0)return;
        var sample=await Query(new{op="samples",vendor=Vendor});
        items.ShowItemToolTips=true;
        foreach(var x in sample.Rows("rows")){
            if(x.N("vendor")!=Vendor)throw new InvalidDataException();
            var it=Add(items,x,x.S("code"),x.S("title"),x.S("color"),x.S("qty")+x.S("unit"),x.S("warehouse"),x.S("origin"),PD.Stamp(x.N("ts")),
                x.Yes("used")?"已登记":x.S("issue")==""?"可预览":"待核对");
            it.ToolTipText=x.S("doc")+"  "+x.S("issue");
        }
    }
    async Task LoadAll(bool ask=true){
        if(ask&&(supplierDirty||dirty||centerDirty||dutyDirty||changed25)&&!Confirm("刷新会放弃未保存的修改，继续？"))return;
        var snapshot=await Query();
        offset=0;Install(snapshot,Vendor);
        await Samples();
        if(tabs.SelectedIndex==3)await Report();
        Tell("已刷新。历史记录不会自动进入发送队列。");
    }
    async Task UpdateState(){
        var snapshot=await Query();
        if(data.N("base")!=snapshot.N("base")){
            InvalidatePlan();proven=false;Tell("网站已修改配置，请先刷新数据。",true);return;
        }
        data=snapshot;PaintStatus();
    }

    async Task Preview(){
        if(!online){Example();return;}
        InvalidatePlan();
        var ids=items.CheckedItems.Cast<ListViewItem>().Select(it=>(int)((Row)it.Tag).N("id")).ToArray();
        if(ids.Length==0){Tell("请先勾选一条或多条进货。",true);return;}
        if(Rule==null){Tell("该厂家还没有试发群。",true);return;}
        await UpdateState();
        var result=await Query(new{op="simulate",ids=ids});
        if(result.Rows("parts").Any(x=>x.N("config")!=data.N("base")))throw new ApplicationException("配置有变化，请刷新后重试。");
        preview.Text=Rule.S("group")+"   /   "+ids.Length+" 条，尚未发送\r\n"+PD.CheckPlan(result,Rule,Vendor,ids);
        plan=result;planned=ids;
        Tell(data.Yes("paused")?"发送已暂停。准备实测时再恢复队列并重新预览。":!PD.Online(data)?"B 未就绪，当前仅预览。":"已核对目标群。回放会实际发送测试文字。");
    }
    void Replay(){
        if(!online||busy||plan==null||data.Yes("paused")||!PD.Online(data)||dirty)return;
        var ids=planned;var previous=plan;var group=Rule.S("group");
        if(!Confirm("将由 B 向「"+group+"」实际发送以下 "+ids.Length+" 条进货测试通知。\r\n\r\n"+PD.CheckPlan(previous,Rule,Vendor,ids)))return;
        InvalidatePlan();
        Run(async delegate{
            var now=await Query();
            if(!PD.Online(now)||now.Yes("paused")||now.N("base")!=data.N("base"))throw new ApplicationException("B 或配置状态已变化，请刷新后重新预览。");
            await Query(new{op="replay",ids=ids,token=previous.S("token")});
            await LoadAll(false);
            tabs.SelectedIndex=2;Tell("已提交 "+ids.Length+" 条至 "+group+"。请查看 B 的回执，勿重复提交。");
        });
    }
    async Task Recipe(bool write){
        if(groups.SelectedIndex<0||mode.SelectedIndex<0||Vendor<=0){Tell("请先选择供应商和试发群。",true);return;}
        var result=await Query(new{op=write?"route":"proof",vendor=Vendor,group=groups.Text,future=future.Text.Trim(),
            inherit=inherit.Checked,mode=Modes[mode.SelectedIndex],@base=data.N("base"),template=pattern.Text.Trim().Replace("\r\n","\n"),note=note.Text.Trim(),arrival=arrival.Text.Trim()});
        if(write){
            await LoadAll(false);Tell("群和模板已保存到网站。");
        }else{
            proven=true;proof.Text=Lines(result.S("text"));Tell("模板校验通过。示例不会进入发送队列。");
        }
    }
    void BuildCenter(){
        var p=Tab("内部通知");
        L(p,"北极星通知中心",22,11,290,44,15,true);
        L(p,"固定内部群   /   接收通知结果   /   不接受进货绑定",322,13,575,40,10);
        L(p,"通知时机",22,62,256,37,11,true);
        int y=105;
        foreach(var v in new[]{sent,posted,issue}){
            v.Text=v==sent?"进货通知已发送":v==posted?"进货已入库":"发送异常";
            v.Bounds=new Rectangle(21,y,282,30);p.Controls.Add(v);
            L(p,v==sent?"B 回读成功或人工确认已发后提醒。":v==posted?"仅新入库并生成进货任务时提醒，排除回放。":"缺厂家、未绑定、发送失败或待核对时提醒。",42,y+29,385,28,9);
            v.CheckedChanged+=CenterEdited;y+=62;
        }
        L(p,"内部模板示例",462,62,185,37,11,true);Box(p,style,713,67,189);
        style.Items.AddRange(new string[]{"厂家优先","商品优先"});style.SelectedIndexChanged+=CenterEdited;
        centerExample=L(p,"",462,109,441,127,10,true);centerExample.BackColor=Bg;centerExample.Padding=new Padding(13,0,8,0);
        saveCenter=B(p,"保存内部规则",714,246,189,SaveCenter,true);
        L(p,"两群联调",22,294,171,34,11,true);
        trialStatus=L(p,"",21,328,879,50,10);
        trial=B(p,"预览联调",714,384,189,PreviewTrial,true);
        stopTrial=B(p,"停止联调",549,384,150,StopTrial);
        L(p,"首条回读后才发第二条，普通队列保持暂停。",21,383,517,36,9);
    }
    void CenterEdited(object sender,EventArgs e){
        if(binding)return;
        centerDirty=true;PaintCenter();Gates();
    }
    void PaintCenter(){
        var r=Center.Get("rules");
        if(!centerDirty){
            var was=binding;binding=true;
            try{
                rulesVersion=r.N("revision");
                sent.Checked=r==null||r.Yes("sent");posted.Checked=r.Yes("posted");issue.Checked=r.Yes("issue");
                style.SelectedIndex=r.S("style")=="商品优先"?1:0;
            }finally{binding=was;}
        }
        var a="厂家：鑫创艺，送至百鑫";var b="商品：刻度半斤红色3件";
        centerExample.Text=(sent.Checked?"进货通知已发送":posted.Checked?"进货已入库":"进货通知待核对")+"\r\n"+
            (style.SelectedIndex==0?a+"\r\n"+b:b+"\r\n"+a)+"\r\n测试2207原单2206 16:25";
        var t=Center.Get("trial");
        trialStatus.Text=TrialActive?"联调 "+t.S("ref")+"    "+t.S("room")+(t.S("manual")==""?" → 北极星通知中心":" · "+t.N("count")+" 次")+"   /   截止 "+PD.Stamp(t.N("until")):
            !online?"登录后可以预览固定样例，并从已绑定厂家中选择试发群。":
            centerDirty?"保存内部规则后再预览。":!sent.Checked?"请先开启并保存「进货通知已发送」。":
            "上方选择已开启进货的厂家。使用固定样例，10 分钟内有效，不重发历史订单。";
    }
    async Task WriteCenter(){
        await Query(new{op="center23",revision=rulesVersion,sent=sent.Checked,posted=posted.Checked,issue=issue.Checked,style=style.Text});
        centerDirty=false;await UpdateState();Tell("内部通知规则已同步到网站。");
    }
    void SaveCenter(){
        if(online&&centerDirty&&!TrialActive&&Confirm("保存内部规则到网站？不会补发历史通知。"))Run(WriteCenter);
    }
    async Task<Row> TrialProof(){
        var t=await Query(new{op="trialProof23",revision=rulesVersion,vendor=Vendor});
        if(!PD.Groups.Contains(t.S("room"))||t.S("room")!=Rule.S("group")||t.S("token")==""||
           !PurchaseFormat.Valid(t.S("supplier"))||PurchaseFormat.Internal(t.S("supplier"))||
           !PurchaseFormat.Internal(t.S("internal")))throw new InvalidDataException();
        return t;
    }
    void PreviewTrial(){
        if(!online||TrialActive||dirty||centerDirty)return;
        Run(async delegate{
            var t=await TrialProof();
            string sample=t.S("room")+"\r\n"+Lines(t.S("supplier"))+"\r\n\r\n北极星通知中心\r\n"+Lines(t.S("internal"));
            if(!data.Yes("paused")||!PD.Online(data)){
                MessageBox.Show(this,sample+"\r\n\r\n请先暂停普通队列并确认 B 在线。","仅预览");return;
            }
            if(!Confirm(sample+"\r\n\r\n确认各试发一条？仅限本批，普通队列保持暂停。"))return;
            await Query(new{op="trial23",vendor=Vendor,revision=rulesVersion,token=t.S("token")});
            await UpdateState();Tell("联调已启动，请在通知记录中核对。");
        });
    }
    void StopTrial(){
        if(online&&TrialActive&&Confirm("停止联调？已获许可的通知仍可能发出。"))
            Run(async delegate{await Query(new{op="pause",value=true});await UpdateState();Tell("联调已停止。");});
    }
    readonly ComboBox method=new ComboBox(),target=new ComboBox(),reason=new ComboBox();
    readonly NumericUpDown copies=new NumericUpDown(),gap=new NumericUpDown();
    readonly TextBox[] fields=Enumerable.Range(0,6).Select(i=>new TextBox()).ToArray();
    readonly ListView cases=new ListView();
    Button manualTest,manualStop,fix,again,handled,ignore,prev,next,verifySent,verifyUnsent;
    Label manualInfo,caseInfo,caseCount;
    int offset;
    bool allCases;
    Row SelectedCase {get{return cases.SelectedItems.Count==1?(Row)cases.SelectedItems[0].Tag:null;}}
    string Target(int room){return room==4?"北极星通知中心":room>=1&&room<=3?PD.Groups[room-1]:"";}
    int Room {get{return method.SelectedIndex==0?target.SelectedIndex+1:method.SelectedIndex==1?
        Array.IndexOf(PD.Groups,Rule.S("group"))+1:4;}}

    readonly CheckBox dutyEnable=new CheckBox(), d1=new CheckBox(),d2=new CheckBox(),d3=new CheckBox();
    readonly TextBox dutyStart=new TextBox(),dutyEnd=new TextBox(),dutySkip=new TextBox();
    readonly ComboBox dutyStyle=new ComboBox(),dutyTarget=new ComboBox();
    Label dutyState,dutyExamples,dutyRecords;
    Button dutySave,dutyTrial;
    bool dutyDirty,loadingDuty;
    long dutyRevision;
    Row Duty {get{return data.Get("duty");}}

    ListView watchList=new ListView();
    Label scanHealth,scanInfo;
    readonly TextBox groupFilter=new TextBox(), aliases25=new TextBox();
    Button save25;
    bool loading25,changed25;
    long current25,revision25;
    Row Directory25 {get{return data.Get("discovery");}}
    Row Selected25 {get{return Directory25.Rows("groups").FirstOrDefault(r=>r.N("room")==current25);}}
    // One global list of internal staff and admins, shared by every customer group.
    Row Staff35 {get{return data==null?null:data.Get("learning35");}}
    void Build25(){
        var page=Tab("群聊监控");
        scanHealth=L(page,"",16,6,607,37,10,true);
        L(page,"查群名",652,8,67,31,10);
        Box(page,groupFilter,720,10,192);
        Table(page,watchList,47,179,"群名|分类|值班|未读|上次查看|上次未读|最新状态",165,85,73,60,141,141,204);
        L(page,"自动识别客户群",17,237,365,30,10,true);
        L(page,"内部人员名单（全局，所有群共用，每行一个）",451,237,350,30,10,true);
        aliases25.Multiline=true;aliases25.ScrollBars=ScrollBars.Vertical;
        Box(page,aliases25,451,272,290);aliases25.Height=99;
        scanInfo=L(page,"",16,277,422,105,10);
        save25=B(page,"保存名单",755,335,157,Save25,true);
        L(page,"进货群不值班。原三个测试群和通知中心保持原用途。其他新群自动值班，点开会标已读。名单内昵称发言视为员工接手。",17,385,889,37,10);
        watchList.SelectedIndexChanged+=delegate{
            if(loading25||watchList.SelectedItems.Count==0)return;
            var row=(Row)watchList.SelectedItems[0].Tag;
            current25=row.N("room");Render25();
        };
        groupFilter.TextChanged+=delegate{if(!loading25)Paint25();};
        aliases25.TextChanged+=delegate{if(!loading25){changed25=true;Gates25();}};
    }
    void Gates25(){
        var s=Staff35;
        bool edit=online&&s!=null;
        aliases25.Enabled=edit;
        save25.Enabled=edit&&changed25&&revision25==s.N("revision");
        groupFilter.Enabled=online;
    }
    void Render25(){
        var r=Selected25;var s=Staff35;
        if(!changed25){
            loading25=true;
            try{
                revision25=s.N("revision");
                aliases25.Text=String.Join("\r\n",Strings(s,"staff"));
            }finally{loading25=false;}
        }
        scanInfo.Text=r==null?"登录网站后选择群聊。B 只登记确认过的群聊，不打开私聊。":
            r.S("name")+"\r\n"+(current25<=4?"原有群由进货和值班规则管理。":r.S("mode")=="进货群"?"只接收进货通知，不参与下班回复。":
            "首次确认 "+PD.Stamp(r.N("first"))+"    "+r.S("proof")+"\r\n"+
            (s!=null&&revision25!=s.N("revision")?"网站已修改内部人员名单，请刷新后再试。":"自动值班，无需登记群名。名单内员工发言视为接手。"))+
            "\r\n"+Duty.Get("rows").Get(current25.ToString()).S("state");
        Gates25();
    }
    void Paint25(){
        var scan=Directory25.Get("scan");
        var groups25=Directory25.Rows("groups");
        scanHealth.Text=!online?"群聊监控  /  登录后查看 B 的扫描结果":
            (data.Yes("paused")?"队列暂停":scan.Yes("full")?"已达容量上限":data.N("now")-scan.N("at")<40?"扫描中":"等待 B 更新")+
            "　"+groups25.Count()+" 群　有未读 "+groups25.Count(r=>r.Yes("unread"))+" 群　最近 "+PD.Stamp(scan.N("at"));
        loading25=true;
        try{
            var top=watchList.Items.Count>0&&watchList.TopItem!=null?watchList.TopItem.Index:0;
            watchList.BeginUpdate();watchList.Items.Clear();
            var shown=groups25.Where(x=>x.S("name").IndexOf(groupFilter.Text.Trim(),StringComparison.CurrentCultureIgnoreCase)>=0).ToList();
            if(!shown.Any(x=>x.N("room")==current25))current25=shown.FirstOrDefault().N("room");
            foreach(var row in shown){
                long id=row.N("room");
                string duty=id==4?"内部":(id<4?Strings(Duty.Get("config"),"rooms").Contains(id.ToString()):row.Yes("duty"))?
                    (Duty.Get("config").Yes("enabled")?"开启":"总关"):"关闭";
                var it=Add(watchList,row,row.S("name"),row.S("mode"),duty,row.Yes("unread")?"有":"—",
                    PD.Stamp(row.N("checked")),PD.Stamp(row.N("badge")),row.S("status"));
                it.Selected=id==current25;
            }
            watchList.EndUpdate();
            if(watchList.Items.Count>top)watchList.TopItem=watchList.Items[top];
        }finally{loading25=false;}
        Render25();
    }
    void Save25(){
        if(!changed25||!online||Staff35==null)return;
        if(!Confirm("保存全局内部人员名单？白天观察和下班值班会同时使用，并重新核对待处理消息。"))return;
        Run(Write25);
    }
    async Task Write25(){
        var saved=Strings(Staff35,"staff");
        var names=aliases25.Lines.Select(x=>x.Trim()).Where(x=>x.Length>0).Distinct().ToArray();
        var remove=saved.Where(x=>!names.Contains(x)).ToArray();
        var add=names.Where(x=>!saved.Contains(x)).ToArray();
        if(remove.Length+add.Length>0)
            await Query(new{op="staff35",revision=revision25,add=add,remove=remove});
        changed25=false;await UpdateState();Tell("已保存内部人员名单。B 将在下次同步时复核。");
    }

    void BuildDuty(){
        var t=Tab("值班管理");
        dutyState=L(t,"",17,6,895,36,11,true);
        dutyEnable.Text="开启每日下班值班";Box(t,dutyEnable,19,53,195);
        L(t,"北京时间",234,52,170,30,10);
        L(t,"晚班开始",18,93,75,30,10);Box(t,dutyStart,97,95,90);
        L(t,"次日结束",219,93,74,30,10);Box(t,dutyEnd,301,95,92);
        L(t,"停班日期（按开始日，多个日期用逗号分隔）",18,133,400,30,10);
        Box(t,dutySkip,19,167,374);
        L(t,"原群范围",18,204,125,30,10,true);
        int n=0;
        foreach(var c in new[]{d1,d2,d3}){
            c.Text=PD.Groups[n];Box(t,c,19+135*n++,236,134);
            c.CheckedChanged+=DutyChanged;
        }
        L(t,"回复模板",19,278,74,30,10);Box(t,dutyStyle,97,278,114);
        dutyStyle.Items.AddRange(new object[]{"标准版","简短版"});
        dutySave=B(t,"保存值班设置",225,275,168,SaveDuty,true);
        L(t,"固定话术  ·  每群每晚最多一句",450,48,454,30,11,true);
        dutyExamples=L(t,"",450,81,457,142,10);
        dutyRecords=L(t,"",450,227,462,90,10,true);
        L(t,"新客户群自动值班。确认新文字后等待 30 秒，先提醒通知中心，回读复核后再回原群。",18,320,889,34,10);
        Box(t,dutyTarget,19,375,176);
        dutyTrial=B(t,"模拟下班 30 分钟",209,371,184,ToggleDuty);
        L(t,"临时测试仅限值班时段外，选中的群与通知中心会实际收到消息。",450,363,452,55,10);
        foreach(var c in new[]{dutyStart,dutyEnd,dutySkip})c.TextChanged+=DutyChanged;
        dutyEnable.CheckedChanged+=DutyChanged;
        dutyStyle.SelectedIndexChanged+=DutyChanged;
    }
    void DutyChanged(object sender,EventArgs e){
        if(loadingDuty||binding||!online)return;
        dutyDirty=true;PaintDuty();DutyGates();
    }
    static string[] Strings(Row row,string key){
        return row==null||!row.ContainsKey(key)?new string[0]:
            ((System.Collections.IEnumerable)row[key]).Cast<object>().Select(x=>x.ToString()).ToArray();
    }
    static string DeskStatus(Row d,long now){
        if(d==null||now-d.N("at")>=22)return "等待 B 更新";
        switch(d.S("status")){
            case "locked":return "B 已锁屏，等待解锁";
            case "ready":return "企微就绪";
            case "restoring":case "background":case "minimized":return "空闲后恢复企微";
            case "multiple":return "请只保留一个企微窗口";
            case "title":return "等待识别群聊";
            case "input":return "等待 B 空闲";
            case "busy":case "draft":return "请检查输入框";
            case "missing":return "请登录企微";
            case "scale":return "请使用 100% 缩放";
            case "scroll":return "请回到聊天底部";
            default:return "等待 B 复核";
        }
    }
    void PaintDuty(){
        var duty=Duty;var cfg=duty.Get("config");
        if(!dutyDirty){
            loadingDuty=true;
            try{
                dutyRevision=cfg.N("revision");
                dutyEnable.Checked=cfg.Yes("enabled");
                dutyStart.Text=cfg==null?"20:00":cfg.S("start");dutyEnd.Text=cfg==null?"09:00":cfg.S("end");
                dutySkip.Text=String.Join("，",Strings(cfg,"skip"));
                dutyStyle.SelectedIndex=cfg.S("style")=="short"?1:0;
                var selectedRooms=cfg==null?new[]{"1","2","3"}:Strings(cfg,"rooms");
                string keep=dutyTarget.Text;
                dutyTarget.Items.Clear();
                int i=0;
                foreach(var c in new[]{d1,d2,d3}){
                    c.Checked=selectedRooms.Contains((++i).ToString());
                    if(c.Checked)dutyTarget.Items.Add(c.Text);
                    if(duty.Yes("trial")&&cfg.N("testRoom")==i)keep=c.Text;
                }
                if(dutyTarget.Items.Count>0)dutyTarget.SelectedIndex=Math.Max(0,dutyTarget.Items.IndexOf(keep));
            }finally{loadingDuty=false;}
        }
        string state=data.Yes("paused")?"队列暂停":duty.Yes("trial")?"临时值班至 "+PD.Stamp(cfg.N("trial")):
            duty.Yes("active")?"值班中":cfg.Yes("enabled")?"等待下班":"已关闭";
        dutyState.Text=cfg==null?"下班值班   /   登录后查看网站设置":state+"    /    "+DeskStatus(duty.Get("desktop"),data.N("now"))+
            (dutyDirty?(dutyRevision!=cfg.N("revision")?"   网站设置有变，请刷新":"   修改尚未保存"):"");
        var wording=duty.Get("templates").Get(dutyStyle.SelectedIndex==1?"short":"standard");
        dutyExamples.Text=String.Join("\r\n",new[]{"night","dawn","morning"}.Select((k,j)=>
            new[]{"晚上　","凌晨　","早上 06:00 起　"}[j]+(wording==null?OfflineWords[j]:wording.S(k))));
        dutyRecords.Text=String.Join("\r\n",PD.Groups.Select((name,j)=>{
            var r=duty.Get("rows").Get((j+1).ToString());
            return name+"　"+(r==null?"暂无新任务":r.S("state")+(r.S("state")=="等待人工"?"  "+Math.Max(0,r.N("due")-data.N("now"))+" 秒":"")+
                (r.S("alertRef")==""?"":"  内部 "+r.S("alertRef"))+(r.S("replyRef")==""?"":"  原群 "+r.S("replyRef")));
        }));
        DutyGates();
    }

    void DutyGates(){
        var cfg=Duty.Get("config");
        bool can=online&&cfg!=null&&!TrialActive;
        foreach(var c in new Control[]{d1,d2,d3,dutyStyle,dutyStart,dutyEnd,dutyEnable,dutySkip})c.Enabled=can;
        bool testing=Duty.Yes("trial");
        dutyTarget.Enabled=can&&!testing&&!dutyDirty;
        dutySave.Enabled=can&&dutyDirty&&cfg.N("revision")==dutyRevision&&(d1.Checked||d2.Checked||d3.Checked);
        dutyTrial.Enabled=can&&!dutyDirty&&(testing||(!Duty.Yes("active")&&!data.Yes("paused")&&dutyTarget.SelectedIndex>=0));
        dutyTrial.Text=testing?"停止临时值班":"模拟下班 30 分钟";
    }
    async Task WriteDuty(){
        var rooms=new[]{d1,d2,d3}.Select((c,i)=>c.Checked?i+1:0).Where(n=>n>0).ToArray();
        await Query(new{op="dutySave",revision=dutyRevision,enabled=dutyEnable.Checked,
            start=dutyStart.Text.Trim(),end=dutyEnd.Text.Trim(),style=dutyStyle.SelectedIndex==1?"short":"standard",
            rooms=rooms,skip=dutySkip.Text.Split(new[]{' ','，',',','\t'},StringSplitOptions.RemoveEmptyEntries)});
        dutyDirty=false;await UpdateState();Tell("值班设置已保存。进货设置保持不变。");
    }
    void SaveDuty(){
        if(online&&dutyDirty&&Confirm("保存值班设置到网站，并结束未发出的旧值班任务？进货设置保持不变。"))Run(WriteDuty);
    }
    void ToggleDuty(){
        int room=Array.IndexOf(PD.Groups,dutyTarget.Text)+1;
        bool start=!Duty.Yes("trial");
        if(!online||room==0||!Confirm(start?"在「"+dutyTarget.Text+"」模拟下班 30 分钟？有新消息且无人接手时会实际通知内部群和原群。":"停止本轮临时值班？"))return;
        Run(async delegate{
            await Query(new{op="dutyTrial",revision=dutyRevision,value=start,room=room});
            await UpdateState();
        });
    }
    static readonly string[] OfflineWords={"收到，设计师已下班，我已通知同事，明天上班后会尽快联系您。","收到，我已通知同事，设计师今天上班后会尽快联系您。","早上好，设计师即将上班，我已通知同事，稍后会联系您。"};

    void BuildTools(){
        var p=Tab("手动测试");
        L(p,"单批测试",18,8,175,36,12,true);
        B(p,"真实进货回放",584,11,155,()=>tabs.SelectedIndex=0);
        B(p,"完整两群流程",753,11,156,()=>tabs.SelectedIndex=4);
        L(p,"测试项目",20,58,99,32,10);Box(p,method,117,60,278);
        method.Items.AddRange(new[]{"仅定位群，不发消息","自定义进货","内部通知样例","模拟异常"});method.SelectedIndex=0;
        L(p,"定位目标",20,101,99,32,10);Box(p,target,117,103,278);
        target.Items.AddRange(PD.Groups);target.Items.Add("北极星通知中心");target.SelectedIndex=1;
        L(p,"异常场景",20,144,99,32,10);Box(p,reason,117,146,278);
        copies.Minimum=1;copies.Maximum=5;gap.Minimum=30;gap.Maximum=180;gap.Increment=5;
        L(p,"测试次数",20,187,99,32,10);Box(p,copies,117,189,74);
        L(p,"间隔（秒）",212,187,101,32,10);Box(p,gap,312,189,83);
        var names=new[]{"商品","颜色","数量","单位","仓库","备注"};
        var sample=new[]{"刻度半斤","红色","3","件","百鑫",""};
        for(int i=0;i<6;i++){
            int x=453+234*(i%2),y=61+43*(i/2);
            L(p,names[i],x,y,50,29,10);Box(p,fields[i],x+53,y,155);
            fields[i].Text=sample[i];fields[i].MaxLength=new[]{16,10,10,2,10,8}[i];
        }
        L(p,"自定义进货使用上方供应商的绑定群。",453,185,455,39,10);
        manualInfo=L(p,"",19,245,889,99,10,true);manualInfo.Padding=new Padding(16,0,12,0);manualInfo.BackColor=Bg;
        L(p,"同名取第一个全名匹配项。切换会话可能标为已读。",21,370,528,48,10);
        manualStop=B(p,"停止联调",566,375,144,StopTrial);
        manualTest=B(p,"预览测试",724,375,184,PreviewManual,true);
        var v=Tab("异常处理");
        caseCount=L(v,"",17,12,447,33,11,true);
        var filter=B(v,"查看全部异常",475,11,158,ToggleCases);
        filter.Name="toggleCases";
        prev=B(v,"上一页",647,11,125,()=>ChangePage(-100));
        next=B(v,"下一页",783,11,125,()=>ChangePage(100));
        Table(v,cases,59,204,"时间|编号|异常原因|商品或说明|内部提醒|状态",129,88,157,255,122,114);
        caseInfo=L(v,"",17,272,895,77,10);caseInfo.BackColor=Bg;caseInfo.Padding=new Padding(13,0,10,0);
        B(v,"通知记录",17,372,145,()=>tabs.SelectedIndex=2);
        fix=B(v,"补充绑定",178,372,145,BindVendor);
        ignore=B(v,"忽略本次",423,372,125,()=>MarkCase("已忽略"));
        handled=B(v,"标记已处理",560,372,148,()=>MarkCase("已处理"));
        again=B(v,"重新预览",721,372,190,RetryCase,true);
        cases.SelectedIndexChanged+=delegate{if(!binding)CaseGates();};
        method.SelectedIndexChanged+=delegate{Gates();};
        target.SelectedIndexChanged+=delegate{Gates();};
    }
    void ToolGates(bool can){
        bool custom=method.SelectedIndex==1;
        foreach(var input in fields)input.Enabled=custom;
        target.Enabled=method.SelectedIndex==0;reason.Enabled=method.SelectedIndex==3;
        manualTest.Enabled=can&&!dirty&&!centerDirty&&Room>0&&(!custom||Rule.S("mode")=="all"||Rule.S("mode")=="sales");
        manualStop.Enabled=online&&TrialActive;
        manualInfo.Text=TrialActive?trialStatus.Text:
            "目标群   "+(Room>0?Target(Room):"请选择已绑定的供应商")+"    /    "+(method.SelectedIndex==0?"仅定位，不会发消息。":"仅发测试样例，不写入 ERP。")+
            "\r\n"+(!online?"登录后可预览测试。":dirty||centerDirty?"请先保存设置。":!manualTest.Enabled?"请先选择已开启进货的厂家。":
            !data.Yes("paused")?"可先预览。执行前请暂停发送队列，结束后手动恢复。":!PD.Online(data)?"等待 B 在线。":"核对预览后再执行。遇到异常停止本批，结束后队列保持暂停。");
        CaseGates();
    }
    void PaintTools(){
        var old=reason.Text;
        reason.Items.Clear();
        if(Center!=null&&Center.ContainsKey("faultTypes"))
            foreach(var s in (System.Collections.IEnumerable)Center["faultTypes"])reason.Items.Add(s);
        if(reason.Items.Count==0)reason.Items.Add("未找到厂家");
        reason.SelectedIndex=Math.Max(0,reason.Items.IndexOf(old));
        if(!online){offset=0;allCases=false;}
        if(offset==0)ShowCases(Center.Rows("cases").ToArray(),0);
        ToolGates(online&&!TrialActive&&Center!=null);
    }
    void ShowCases(Row[] rows,int pos){
        var keep=SelectedCase.S("id");
        offset=pos;
        cases.BeginUpdate();cases.Items.Clear();
        foreach(var r in rows){
            if(!allCases&&r.S("state")!="待处理")continue;
            string status=r.S("delivery");
            Add(cases,r,PD.Stamp(r.N("created")),r.S("ref"),(r.Yes("demo")?"模拟 · ":"")+r.S("reason"),
                r.S("title")+r.S("color")+" "+r.S("qty"),States.ContainsKey(status)?States[status]:"仅记录",r.S("state")).Selected=r.S("id")==keep;
        }
        cases.EndUpdate();
        caseCount.Text="待处理 "+Center.N("openCount")+" 条    /    "+(allCases?"全部记录":"待处理记录")+"    /    第 "+(pos/100+1)+" 页";
        tabs.TabPages[6].Controls["toggleCases"].Text=allCases?"只看待处理":"查看全部异常";
        prev.Enabled=online&&pos>0;next.Enabled=online&&rows.Length==100&&(allCases||Center.N("openCount")>pos+100);
        if(cases.Items.Count>0&&cases.SelectedItems.Count==0)cases.Items[0].Selected=true;
        CaseGates();
    }
    void ToggleCases(){allCases=!allCases;ShowCases(Center.Rows("cases").ToArray(),0);}
    void ChangePage(int by){
        int n=Math.Max(0,offset+by);
        Run(async delegate{var page=await Query(new{op="caseList",offset=n});ShowCases(page.Rows("rows").ToArray(),n);});
    }
    void CaseGates(){
        var r=SelectedCase;
        bool reviewFirst=r.S("jobState")=="review";
        bool active=online&&r.S("state")=="待处理"&&!reviewFirst;
        fix.Enabled=active&&!r.Yes("demo")&&r.N("vendor")>0&&keys.Contains((int)r.N("vendor"));
        handled.Enabled=ignore.Enabled=active;
        again.Enabled=active&&r.Yes("retry")&&!r.Yes("demo")&&!TrialActive&&!dirty&&!centerDirty;
        caseInfo.Text=!online?"登录后查看缺厂家、未绑定、定位和发送异常。":r==null?"当前没有选中异常。":
            String.Join("  ",new[]{data.Get("vendors").S(r.S("vendor")),r.S("warehouse"),r.S("title"),r.S("color"),r.S("qty"),r.S("reason")})+
            "\r\n"+(reviewFirst?"请到「通知记录」核实原群是否已发。":r.S("state")!="待处理"?r.S("state"):
            again.Enabled?"修正原始资料或补绑后再预览。恢复普通队列后才能重新触发。":"仅更新处理状态，不重发通知。");
    }
    Row ManualBody(){
        var modes=new[]{"search","custom","internal","fault"};
        return new Row{{"op","manualPreview"},{"mode",modes[method.SelectedIndex]},{"room",Room},
            {"vendor",Vendor},{"count",(int)copies.Value},{"gap",(int)gap.Value},{"reason",reason.Text},
            {"title",fields[0].Text.Trim()},{"color",fields[1].Text.Trim()},{"qty",fields[2].Text.Trim()},
            {"unit",fields[3].Text.Trim()},{"warehouse",fields[4].Text.Trim()},{"note",fields[5].Text.Trim()}};
    }
    string CheckManual(Row result,int room,int count,bool locate){
        var parts=result.Rows("parts").ToArray();
        if(result.S("token")==""||Target(room)==""||parts.Length!=count||count<1||count>5)throw new InvalidDataException();
        foreach(var part in parts){
            string text=part.S("text");
            if(part.N("room")!=room||(locate?text!="仅定位"+Target(room):
                !PurchaseFormat.Valid(text)||PurchaseFormat.Internal(text)!=(room==4)))throw new InvalidDataException();
        }
        return Target(room)+"  ·  "+count+" 次\r\n\r\n"+String.Join("\r\n\r\n",parts.Select(x=>Lines(x.S("text"))));
    }
    void PreviewManual(){
        if(!online||TrialActive||dirty||centerDirty)return;
        Run(async delegate{
            var body=ManualBody();var result=await Query(body);
            bool locate=body.S("mode")=="search";
            string text=CheckManual(result,(int)body.N("room"),(int)body.N("count"),locate);
            if(!data.Yes("paused")||!PD.Online(data)){
                MessageBox.Show(this,text+"\r\n\r\n请先暂停普通队列并确认 B 在线，再预览执行。","仅预览");return;
            }
            if(!Confirm(text+"\r\n\r\n间隔 "+body.S("gap")+" 秒。"+(locate?"仅定位，不发送。":"确认实际试发？")+
               " 结束后队列保持暂停。"))return;
            body["op"]="manualStart";body["token"]=result.S("token");
            await Query(body);InvalidatePlan();await UpdateState();
            tabs.SelectedIndex=2;Tell("已提交。请看通知记录，在「手动测试」可停止联调。");
        });
    }
    void BindVendor(){
        int idx=keys.IndexOf((int)SelectedCase.N("vendor"));
        if(!online||idx<0)return;
        tabs.SelectedIndex=1;vendors.SelectedIndex=idx;
    }
    void MarkCase(string state){
        var r=SelectedCase;
        if(!online||r==null||!Confirm(r.S("reason")+" · "+r.S("ref")+"\r\n标记为"+state+"？不会重发，尚未发出的异常提醒会取消。"))return;
        Run(async delegate{
            await Query(new{op="caseAction",id=r.S("id"),revision=r.N("revision"),state=state});
            offset=0;await UpdateState();Tell("异常状态已更新。");
        });
    }
    void RetryCase(){
        var r=SelectedCase;
        if(!online||!r.Yes("retry")||r.Yes("demo")||TrialActive)return;
        Run(async delegate{
            var body=new Row{{"op","casePreview"},{"id",r.S("id")},{"revision",r.N("revision")}};
            var proof=await Query(body);var parts=proof.Rows("parts").ToArray();
            if(parts.Length!=1||parts[0].N("room")<1||parts[0].N("room")>3)throw new InvalidDataException();
            string text=CheckManual(proof,(int)parts[0].N("room"),1,false);
            if(data.Yes("paused")||!PD.Online(data)){MessageBox.Show(this,text+"\r\n请先恢复普通队列并确认 B 在线。","仅预览");return;}
            if(!Confirm(text+"\r\n\r\n确认重新触发这条进货通知？"))return;
            body["op"]="caseRetry";body["token"]=proof.S("token");await Query(body);
            offset=0;InvalidatePlan();await UpdateState();tabs.SelectedIndex=2;Tell("已重新提交，请查看回执。");
        });
    }

    void SaveRule(){
        if(centerDirty){Tell("请先保存内部通知规则。",true);return;}
        if(online&&dirty&&proven&&Confirm("保存到网站并应用于新进货？\r\n\r\n"+vendors.Text+"  →  "+groups.Text+"\r\n"+mode.Text+"\r\n"+pattern.Text))
            Run(()=>Recipe(true));
    }
    void SwitchQueue(){
        if(!online)return;
        bool resume=data.Yes("paused");
        string pending=String.Join("\n",data.Rows("jobs").Where(j=>j.S("state")=="queued").Select(j=>PD.Destination(j.Get("data"))+"  "+j.Get("data").S("text")).Take(6));
        if(resume&&!PD.Online(data)){Tell("B 进货模块未就绪。请先打开 B 的进货通知程序，再刷新数据。",true);return;}
        if(!Confirm(resume?"恢复后，未过期的待发通知和后续匹配的新进货会实际发到已绑定的正式群或测试群。请先核对通知记录。\r\n"+pending:
            "暂停进货和内部通知？已取得发送许可的通知仍可能完成。"))return;
        InvalidatePlan();
        Run(async delegate{
            if(resume){
                var now=await Query();
                if(!PD.Online(now)||!now.Yes("paused")||now.N("base")!=data.N("base")||
                  !now.Rows("jobs").Where(j=>j.S("state")=="queued").Select(j=>j.S("id")).SequenceEqual(data.Rows("jobs").Where(j=>j.S("state")=="queued").Select(j=>j.S("id"))))
                    throw new ApplicationException("队列已变化，刷新核对后再继续。");
            }
            await Query(new{op="pause",value=!resume});await UpdateState();
            Tell(resume?"发送队列已恢复。回放前请重新预览。":"发送已暂停，进货对照仍继续记录。");
        });
    }
    void CheckDelivery(bool delivered){
        if(!online||jobs.SelectedItems.Count!=1)return;
        var j=(Row)jobs.SelectedItems[0].Tag;
        var d=j.Get("data");
        if(j.S("state")!="review"||d.S("ref")==""||PD.Destination(d)=="未识别群")return;
        var label=delivered?"已经发出":"未发出";
        if(!Confirm(PD.Destination(d)+"   "+d.S("ref")+"\r\n"+Lines(d.S("text"))+
            "\r\n\r\n请核对原群。确认"+label+"？不会重发原通知，可能触发内部提醒。"))return;
        Run(async delegate{
            await Query(new{op=delivered?"verified":"unsent",id=j.S("id")});
            offset=0;await UpdateState();Tell("人工已核实"+label+"。");
        });
    }
    void CancelJob(){
        if(!online||jobs.SelectedItems.Count!=1)return;
        var j=(Row)jobs.SelectedItems[0].Tag;
        if(j.S("state")=="queued"&&Confirm("取消待发通知？不变更 ERP 入库记录。\r\n"+j.Get("data").S("text")))
            Run(async delegate{await Query(new{op="cancel",id=j.S("id")});await UpdateState();Tell("已取消待发通知。");});
    }
    async Task Report(){
        var result=await Query(new{op="report",date=date.Value.ToString("yyyy-MM-dd")});
        ShowReport(result);await UpdateState();
    }
    void ShowReport(Row result){
        var rows=result.Rows("rows").ToList();
        long selectedRow=report.SelectedItems.Count==0?0:((Row)report.SelectedItems[0].Tag).N("id");
        string chosen=mark.Text;
        string was=selectedRow==0?"":((Row)report.SelectedItems[0].Tag).S("mark");
        report.BeginUpdate();report.Items.Clear();report.ShowItemToolTips=true;
        foreach(var r in rows){
            var it=Add(report,r,r.S("origin"),r.S("mode"),r.S("code"),r.S("color"),r.S("qty")+r.S("unit"),
                r.S("group"),State(r),r.S("mark"),r.S("elapsed")==""?"—":r.S("elapsed")+"秒");
            if(selectedRow!=0&&r.N("id")==selectedRow){it.Selected=true;if(was==r.S("mark"))mark.SelectedItem=chosen;}
            it.ToolTipText=r.S("doc")+"  "+r.S("warehouse")+"\r\n"+r.S("text")+"  "+r.S("reason");
        }
        report.EndUpdate();
        int checkedCount=rows.Count(r=>r.S("mark")!="未核对");
        metrics.Text="全部 "+rows.Count+" 条     B 已回读 "+rows.Count(r=>r.S("state")=="confirmed")+" 条     人工核对 "+checkedCount+" 条     正确率 "+
            (checkedCount==0?"待核对":(100.0*rows.Count(r=>r.S("mark")=="正确")/checkedCount).ToString("0.0")+"%");
    }
    void Mark(){
        if(!online||report.SelectedItems.Count!=1||mark.SelectedIndex<0)return;
        Row r=(Row)report.SelectedItems[0].Tag;
        var value=mark.Text;
        if(value==r.S("mark"))return;
        Run(async delegate{
            ShowReport(await Query(new{op="mark",mark=value,item=r.N("id"),was=r.S("mark"),date=date.Value.ToString("yyyy-MM-dd")}));
            Tell("已保存核对结果，不会重发。");
        });
    }
#if UNIFIED
    internal bool Editing {get{return busy||supplierDirty||dirty||centerDirty||dutyDirty||changed25;}}
    internal string Connection {get{return line.Text;}}
    internal int PageCount {get{return tabs.TabCount;}}
    internal bool SafeExample {get{return !online&&!bindSupplier.Enabled&&!unbindSupplier.Enabled&&!replay.Enabled&&!save.Enabled&&!pause.Enabled;}}
    internal void Visit(int page){tabs.SelectedIndex=page;}
    internal void DisposeDesk(){tick.Dispose();api=null;Dispose();}
#else
    internal void OpenWorker(){
        string exe=Path.Combine(Lab,"Notice22.exe");
        if(!IsB||!File.Exists(exe)){Tell("仅能在已安装进货模块的 B 工位启动。",true);return;}
        if(ManagerOpen()){Tell("B 已有企微任务窗口，不能重复启动。");return;}
        if(!Confirm("启动 B 进货通知？请让企微停在任一测试群或通知中心，草稿留空。B 会按完整群名搜索。队列恢复后会执行网站任务。F10 停止。"))return;
        try{
            if(blockReader!=null)blockReader();
            Process.Start(new ProcessStartInfo(exe){WorkingDirectory=Lab,UseShellExecute=false});
            Tell("请切回企微前台。B 的进货通知独立运行，F10 可停止。");
        }catch{Tell("未能启动 B 的常驻程序，请检查安装目录。",true);}
    }
#endif
}
