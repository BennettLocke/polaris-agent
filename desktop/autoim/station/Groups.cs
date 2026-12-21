using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Text;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Windows.Forms;
using System.Threading.Tasks;

sealed partial class Watch {
    sealed class Book {
        public string[] names {get;set;}
        public int[] enabled {get;set;}
        public string[][] staff {get;set;}
        public static Book Initial(){
            return new Book{names=new[]{"北极星测试群","北极星测试群2","北极星测试群3"},enabled=new[]{1,2,3}};
        }
        public void Check(){
            if(staff==null)staff=names.Select(n=>new string[0]).ToArray();
            if(staff.Length!=names.Length||staff.Any(a=>a==null||a.Length>24||
                a.Any(t=>String.IsNullOrWhiteSpace(t)||t.Length>48)))throw new InvalidDataException();
            if(names.Length<2||names.Length>9||!names.Take(2).SequenceEqual(Initial().names.Take(2))||
               names.Distinct().Count()!=names.Length||enabled.Length==0||
               enabled.Distinct().Count()!=enabled.Length||enabled.Any(n=>n<1||n>names.Length)||
               names.Any(n=>n==null||n.Length<2||n.Length>16||n.Contains("...")||
                   n.Normalize(NormalizationForm.FormKC)!=n||
                   n.Any(c=>char.IsWhiteSpace(c)||char.IsControl(c)||char.IsSurrogate(c)||
                     char.GetUnicodeCategory(c)==System.Globalization.UnicodeCategory.Format)))
                throw new InvalidDataException();
        }
        public static Book Load(string path){
            if(!File.Exists(path)){var first=Initial();first.Check();return first;}
            byte[] clear=ProtectedData.Unprotect(File.ReadAllBytes(path),null,DataProtectionScope.CurrentUser);
            var b=Json.Deserialize<Book>(Encoding.UTF8.GetString(clear));
            b.Check();return b;
        }
        public void Store(string path){
            Check();
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            var data=ProtectedData.Protect(Encoding.UTF8.GetBytes(Json.Serialize(this)),null,DataProtectionScope.CurrentUser);
            string tmp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
            File.WriteAllBytes(tmp,data);
            try{
                var copy=Load(tmp);
                if(!copy.names.SequenceEqual(names)||!copy.enabled.SequenceEqual(enabled)||Json.Serialize(copy.staff)!=Json.Serialize(staff))throw new InvalidDataException();
                if(File.Exists(path))File.Replace(tmp,path,null);
                else File.Move(tmp,path);
            }finally{if(File.Exists(tmp))File.Delete(tmp);}
        }
    }

    static readonly string BookPath=Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.LocalApplicationData),@"Polaris\Reader-v08\groups.dat");
    Book book;
    Form archiveWindow;
    bool EnabledGroup(int n){return book!=null&&book.enabled.Contains(n);}
    string GroupLabel(int n){return book!=null&&n>=1&&n<=book.names.Length?book.names[n-1]:"未绑定";}
    bool LoadGroups(bool persist){
        try{
            var nextBook=Book.Load(BookPath);
            if(persist&&!File.Exists(BookPath))nextBook.Store(BookPath);
            book=nextBook;
            view.Items.Clear();view.Items.Add("当前可见消息");
            for(int i=1;i<=book.names.Length;i++)
                view.Items.Add(GroupLabel(i)+(EnabledGroup(i)?" · 近期记录":" · 已停用"));
            view.Items.Add("全部群 · 回复判断");
            view.Items.Add("当前群 · 智能回复预演");
            view.SelectedIndex=0;
            subtitle.Text="已启用 "+book.enabled.Length+" 个群，点击「群管理」查看范围";
            return true;
        }catch{
            book=null;subtitle.Text="无法读取本机群设置，已停读，请检查当前 Windows 账号";
            return false;
        }
    }

    Form Dialog(string title,int w,int h){
        return new Form{Text=title,ClientSize=new Size(w,h),Font=Font,BackColor=BackColor,
            ForeColor=ForeColor,ShowInTaskbar=false,StartPosition=FormStartPosition.CenterParent,
            FormBorderStyle=FormBorderStyle.FixedDialog,MaximizeBox=false,MinimizeBox=false,
            AutoScaleDimensions=new SizeF(96,96),AutoScaleMode=AutoScaleMode.Dpi};
    }
    static T Place<T>(Form form,T control,int x,int y,int w,int h) where T:Control{
        control.SetBounds(x,y,w,h);form.Controls.Add(control);return control;
    }
    string[] EditStaff(int group,string name,string[] original,bool edit){
        using(var f=Dialog("群内员工 · "+name,460,349)){
            Place(f,new Label{Text="填写画面上的完整昵称，每行一个，只对这个群有效。\r\n带微信标识时填写「昵称@微信」。空名单只认本机右侧消息。"},18,17,424,52);
            var values=Place(f,new TextBox{Multiline=true,ScrollBars=ScrollBars.Vertical,ReadOnly=!edit,
                Text=String.Join("\r\n",original)},18,74,424,165);
            var note=Place(f,new Label{Text="同名无法核实身份。确认后还需在群管理中保存设置。"},18,251,425,30);
            var ok=Place(f,new Button{Text="确认名单",Enabled=edit},315,295,127,36);
            Place(f,new Button{Text="关闭",DialogResult=DialogResult.Cancel},198,295,108,36);
            var chosen=original;
            ok.Click+=(s,e)=>{
                var lines=values.Lines.Select(n=>n.Trim().Normalize(NormalizationForm.FormKC))
                    .Where(n=>n.Length>0).Distinct().ToArray();
                if(lines.Length>24||lines.Any(n=>n.Length>48||n.Any(Char.IsControl))){
                    note.Text="每群最多 24 个昵称，每个不超过 48 个字符。";return;
                }
                chosen=lines;f.Close();
            };
            f.ShowDialog();return chosen;
        }
    }
    void GroupManager(){
        if(book==null&&!LoadGroups(false))return;
        // Saving requires a stopped observer. This also invalidates all navigation state.
        bool edit=stopped;
        using(var f=Dialog("北极星 · 群管理",520,456)){
            Place(f,new Label{Text=edit?"勾选允许读取的群。每个群单独保留档案，停用不会删除记录。":
                "观察中只显示当前设置。如需修改，请先暂停观察。",ForeColor=Color.Teal},20,18,480,28);
            var list=Place(f,new CheckedListBox{CheckOnClick=true,IntegralHeight=false,Enabled=edit},20,53,480,224);
            for(int n=1;n<=book.names.Length;n++)list.Items.Add(GroupLabel(n),EnabledGroup(n));
            var teams=book.staff.ToList();
            var input=Place(f,new TextBox{MaxLength=32,Enabled=edit},20,292,223,30);
            var add=Place(f,new Button{Text="添加群",Enabled=edit},250,289,93,33);
            var members=Place(f,new Button{Text="选中群 · 员工昵称",Enabled=edit},350,289,150,33);
            list.SelectedIndex=0;
            var info=Place(f,new Label{Text="填写完整且唯一的群名，2 至 16 个字符，不含空格，最多登记 9 个群。\r\n只添加已获授权的群。同名会话无法可靠区分。"},20,336,486,50);
            members.Click+=(s,e)=>{
                int n=list.SelectedIndex;
                if(n<0)return;
                teams[n]=EditStaff(n+1,list.Items[n].ToString(),teams[n],edit);
                info.Text="本群已填写 "+teams[n].Length+" 个员工昵称，点击保存后生效。";
            };
            add.Click+=(s,e)=>{
                string value=input.Text.Trim().Normalize(NormalizationForm.FormKC);
                try{
                    new Book{names=list.Items.Cast<string>().Concat(new[]{value}).ToArray(),enabled=new[]{1}}.Check();
                    teams.Add(new string[0]);list.SelectedIndex=list.Items.Add(value,true);input.Clear();info.Text="已加入列表。点「保存设置」后生效。";
                }catch{info.Text="请检查群名长度、重复、空格或数量上限。";}
            };
            var save=Place(f,new Button{Text="保存设置",Enabled=edit,BackColor=Color.Teal,ForeColor=Color.White,FlatStyle=FlatStyle.Flat},371,397,130,39);
            Place(f,new Button{Text="关闭",DialogResult=DialogResult.Cancel},244,397,110,39);
            save.Click+=(s,e)=>{
                if(!stopped||!WeWindow.Unlocked())return;
                if(input.Text.Trim().Length!=0){info.Text="请先点击添加群或清空群名输入框。";return;}
                if(list.CheckedIndices.Count==0){info.Text="请至少选择一个群，停止全部读取可保持观察暂停。";return;}
                try{
                    var updated=new Book{names=list.Items.Cast<string>().ToArray(),staff=teams.ToArray(),
                        enabled=list.CheckedIndices.Cast<int>().Select(n=>n+1).ToArray()};
                    updated.Store(BookPath);
                    LoadGroups(false);f.Close();
                }catch{info.Text="无法安全保存设置，原配置未清空。";}
            };
            f.ShowDialog(FindForm());
        }
    }

    sealed class PageResult {
        public string text {get;set;}
        public int group {get;set;}
        public int page {get;set;}
        public bool more {get;set;}
        public int total {get;set;}
        public int pending {get;set;}
        public int holes {get;set;}
        public int fixedCount {get;set;}
    }
    static async Task<PageResult> QueryArchive(int g,string query,int page,int mode,string isolated=null){
        var psi=new ProcessStartInfo(Path.GetFullPath(Path.Combine(Home,@"..\runtime\python.exe")),"-I -B -X utf8 integrated.py --archive"){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Home,
            RedirectStandardError=true,RedirectStandardOutput=true,RedirectStandardInput=true};
        if(isolated!=null)psi.EnvironmentVariables["LOCALAPPDATA"]=isolated;
        using(var p=Process.Start(psi)){
            p.ErrorDataReceived+=(s,e)=>{};p.BeginErrorReadLine();
            try{
                var data=Encoding.UTF8.GetBytes(Json.Serialize(new{group=g,query,page,mode})+"\n");
                await p.StandardInput.BaseStream.WriteAsync(data,0,data.Length);
                await p.StandardInput.BaseStream.FlushAsync();
                var job=p.StandardOutput.ReadToEndAsync();
                if(await Task.WhenAny(job,Task.Delay(20000))!=job)throw new TimeoutException();
                string output=await job;
                var result=new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<PageResult>(output.Trim());
                if(result==null||result.group!=g||result.page!=page)throw new InvalidDataException();
                return result;
            }finally{if(!p.HasExited)p.Kill();}
        }
    }

    void CloseArchive(){
        if(archiveWindow!=null&&!archiveWindow.IsDisposed)archiveWindow.Close();
        archiveWindow=null;
    }
    void BrowseArchive(){
        if(!WeWindow.Unlocked()||book==null||(!File.Exists(BookPath)&&!LoadGroups(true)))return;
        using(var f=Dialog("北极星 · 分群档案",660,580)){
            archiveWindow=f;
            var groups=Place(f,new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList},18,16,354,30);
            groups.Items.AddRange(book.names);
            groups.SelectedIndex=view.SelectedIndex>0?view.SelectedIndex-1:book.enabled[0]-1;
            var filter=Place(f,new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList},384,16,255,30);
            filter.Items.AddRange(new object[]{"全部记录","实时新增","待核对","中断快照","上屏补读"});
            filter.SelectedIndex=0;
            var input=Place(f,new TextBox{MaxLength=80},18,58,380,30);
            var go=Place(f,new Button{Text="查昵称或正文"},410,55,142,32);
            var clear=Place(f,new Button{Text="清空"},561,55,78,32);
            var note=Place(f,new Label{ForeColor=Color.Teal},18,101,620,28);
            var content=Place(f,new TextBox{Multiline=true,ReadOnly=true,BackColor=Color.White,
                ScrollBars=ScrollBars.Vertical,ShortcutsEnabled=false},18,130,621,332);
            var label=Place(f,new Label(),18,480,240,30);
            var prior=Place(f,new Button{Text="上一页"},311,473,101,34);
            var nextPage=Place(f,new Button{Text="下一页"},421,473,101,34);
            Place(f,new Button{Text="关闭",DialogResult=DialogResult.Cancel},533,473,106,34);
            Place(f,new Label{Text="按本机观察时间从新到旧显示，最多保留 7 天。昵称来自画面，可能存在误识别。\r\n中断和布局变化时会保留快照，部分内容可能重复。查档案不会操作企业微信。",ForeColor=Color.DimGray},18,521,620,52);
            int page=0;
            bool busy=false;
            Func<int,Task> load=async index=>{
                if(busy||!WeWindow.Unlocked())return;
                busy=true;
                prior.Enabled=nextPage.Enabled=groups.Enabled=filter.Enabled=input.Enabled=go.Enabled=clear.Enabled=false;
                note.Text="正在读取本机加密档案…";content.Clear();label.Text="";
                try{
                    int g=groups.SelectedIndex+1;
                    var result=await QueryArchive(g,input.Text,index,filter.SelectedIndex);
                    if(archiveWindow!=f||f.IsDisposed||!WeWindow.Unlocked())return;
                    note.Text=String.Format("{0}   ·   实时新增 {1}    待核对 {2}    未衔接 {3} 段    已接回 {4} 段",
                        EnabledGroup(g)?"已启用":"已停用",result.total,result.pending,result.holes,result.fixedCount);
                    content.Text=String.IsNullOrEmpty(result.text)?"没有匹配的记录":result.text;
                    page=index;label.Text="第 "+(page+1)+" 页    每页最多 12 条";
                    prior.Enabled=page>0;nextPage.Enabled=result.more;
                }catch{
                    if(archiveWindow==f&&!f.IsDisposed)note.Text="档案读取失败，请检查当前 Windows 账号。";
                }finally{
                    busy=false;
                    if(archiveWindow==f&&!f.IsDisposed)groups.Enabled=filter.Enabled=input.Enabled=go.Enabled=clear.Enabled=true;
                }
            };
            input.TextChanged+=(s,e)=>{prior.Enabled=nextPage.Enabled=false;};
            go.Click+=async(s,e)=>await load(0);
            clear.Click+=async(s,e)=>{input.Clear();await load(0);};
            groups.SelectedIndexChanged+=async(s,e)=>{input.Clear();await load(0);};
            filter.SelectedIndexChanged+=async(s,e)=>await load(0);
            prior.Click+=async(s,e)=>await load(page-1);
            nextPage.Click+=async(s,e)=>await load(page+1);
            f.Shown+=async(s,e)=>await load(0);
            f.AcceptButton=go;
            try{f.ShowDialog(FindForm());}finally{archiveWindow=null;content.Clear();input.Clear();}
        }
    }
    public static int ArchiveCheck(){
        string test=Path.Combine(Path.GetTempPath(),"polaris-ui-"+Guid.NewGuid().ToString("N"));
        string config=Path.Combine(test,@"Polaris\Reader-v08\groups.dat");
        try{
            var b=Book.Initial();
            b.Store(config);b.enabled=new[]{1,3};b.staff[2]=new[]{"模拟员工"};b.Store(config);
            if(!Book.Load(config).enabled.SequenceEqual(b.enabled))return 1;
            var job=Task.Run(()=>QueryArchive(3,"测试",0,0,test));
            return job.Wait(30000)&&job.Result.text==""?0:1;
        }catch{return 1;}
        finally{
            if(File.Exists(config))File.Delete(config);
            foreach(string p in new[]{Path.GetDirectoryName(config),Path.Combine(test,"Polaris"),test})
                if(Directory.Exists(p)&&!Directory.EnumerateFileSystemEntries(p).Any())Directory.Delete(p);
        }
    }
}
