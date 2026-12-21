using System;
using System.Drawing;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

sealed partial class Watch {
    const double Limit=480; // bounded observation shift, never start on login
    const int Interval=15;
    readonly Action<string> report;
    readonly Func<bool> allowed;
    readonly Label flags=new Label(), extra=new Label();
    readonly CheckBox poll=new CheckBox();
    readonly ComboBox view=new ComboBox();
    string[] histories;
    string current="",nav="",brief="";
    int expected,failRow,switches,confirmed;
    bool held;
    readonly Stopwatch monotonic=Stopwatch.StartNew();
    long next,deadline,priorityAt;
    readonly Label judgment=new Label();
    int ruleMinutes=5,activeMinutes=5;
    readonly CheckBox previewOpt=new CheckBox();
    bool previewOn;
    string shownDraft="";
    string board="",previousDecision="";
    public void SetRuleMinutes(int m){if(m>=1&&m<=1440)ruleMinutes=m;}
    bool DecisionChanged(Sample r){
        if(r.group<=0||r.visible==null||r.state=="back")return false;
        string currentKey=r.group+"/"+N(r.visible,"judge"+r.group)+"/"+
            N(r.visible,"human"+r.group)+"/"+N(r.visible,"atHits"+r.group)+"/"+N(r.visible,"pState");
        bool changed=currentKey!=previousDecision;
        previousDecision=currentKey;
        return changed||N(r.visible,"priorityPick")!=0;
    }
    string ReplyStatus(Sample r,int g){
        var v=r.visible;
        int left=N(v,"left"+g);
        int code=N(v,"judge"+g);
        if(g==r.group&&(r.state=="checking"||r.state=="blind"||r.state=="scroll"))
            return "复核画面中 · 暂不判断";
        if(g!=r.group&&code==0)return "暂无待答问题";
        switch(code){
            case 1:return left==0?"已到时 · 待回群复核":"等待人工回复 · 剩余 "+(left/60)+" 分 "+(left%60)+" 秒";
            case 2:return "建议回复 · 疑似 @北极星，需核实";
            case 3:return "建议回复 · 等待超时，未见人工回复";
            case 4:return "无需回复 · 已见人工发言";
            case 5:
                if(g!=r.group)return "请回群复核";
                if(N(v,"tailHold")!=0)return "请复核款号或正文";
                switch(N(v,"reviewWhy")){
                    case 3:return "提及与正文未分开 · 暂无建议";
                    case 4:return "昵称与员工名单待复核";
                    default:return "新旧画面未衔接 · 暂无建议";
                }
            case 6:return "待回群复核 · "+(N(v,"dueHits"+g)>0?"有待答记录":"有提及或已到时");
            case 7:return "请人工处理 · 涉及敏感事项";
            default:return "无需回复 · 暂无新问题";
        }
    }
    void ShowJudgment(Sample r){
        judgment.ForeColor=Color.Teal;
        if(r.group<=0){judgment.Text="未核实群聊 · 暂不判断";board="";return;}
        if(r.state=="back"){judgment.Text="补读历史中 · 不触发判断";return;}
        int code=N(r.visible,"judge"+r.group);
        if(code==2||code==3||code==7)judgment.ForeColor=Color.DarkOrange;
        judgment.Text=ReplyStatus(r,r.group)+"   ·   仅判断";
        board=String.Join("\r\n\r\n",book.enabled.Select(n=>GroupLabel(n)+"    "+ReplyStatus(r,n)+
            "\r\n提及 "+N(r.visible,"atHits"+n)+"    到时 "+N(r.visible,"dueHits"+n)+
            "    本机发言 "+N(r.visible,"rightHits"+n)+"    员工发言 "+N(r.visible,"staffHits"+n)));
    }
    Mutex gate;

    [StructLayout(LayoutKind.Sequential)]struct InputInfo{public uint Size,Time;}
    [DllImport("user32.dll")]static extern bool GetLastInputInfo(ref InputInfo info);
    [DllImport("user32.dll")]static extern bool ClientToScreen(IntPtr h,ref Point p);
    [DllImport("user32.dll")]static extern bool ScreenToClient(IntPtr h,ref Point p);
    [DllImport("user32.dll")]static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32.dll")]static extern IntPtr GetAncestor(IntPtr h,uint flags);
    [DllImport("user32.dll")]static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll",SetLastError=true)]static extern IntPtr SendMessageTimeout(
        IntPtr h,uint message,IntPtr w,IntPtr l,uint flags,uint ms,out IntPtr result);

    int scanGroup,scanSteps,scanDown,rounds,recovered,missed;
    uint scanInput;
    long scanStart;
    bool returning;
    readonly long[] scannedAt=new long[10];

    bool Quiet(bool first){
        var info=new InputInfo{Size=(uint)Marshal.SizeOf(typeof(InputInfo))};
        if(!GetLastInputInfo(ref info)||!Idle())return false;
        if(first)scanInput=info.Time;
        return info.Time==scanInput;
    }
    bool Wheel(WeWindow win,Sample r,byte[] original,Bitmap now,int delta){
        if(!poll.Checked||!allowed()||stopped||!win.Same()||!Quiet(false)
           ||!ValidBounds(r.chatBox,now)||r.group!=scanGroup)return false;
        int[] b=r.chatBox;
        if(b[2]-b[0]<275||b[3]-b[1]<120||b[1]<r.titleBox[3])return false;
        // Restrict wheel delivery to the covered chat client, not global input.
        int[] band={b[0]+4,b[1]+4,b[2]-22,b[3]-4};
        if(!Matches(now,original,band))return false;
        var pt=new Point((b[0]+b[2])/2,(b[1]+b[3])/2);
        if(!ClientToScreen(win.Handle,ref pt))return false;
        IntPtr childAtPoint=WindowFromPoint(pt);
        uint process;
        if(childAtPoint==IntPtr.Zero||GetAncestor(childAtPoint,2)!=win.Handle||
           GetWindowThreadProcessId(childAtPoint,out process)==0||process!=win.Pid||
           !Quiet(false)||!win.Same()||WindowFromPoint(pt)!=childAtPoint)return false;
        IntPtr result;
        return SendMessageTimeout(childAtPoint,0x020A,new IntPtr(delta<<16),
            new IntPtr((pt.Y<<16)|(pt.X&65535)),0x22,450,out result)!=IntPtr.Zero;
    }
    void CancelScan(string reason){
        scanGroup=0;missed++;StopPolling(reason);
    }

    void ReadOlder(WeWindow win,Sample r,byte[] original,Bitmap frame){
        if(scanGroup==0||!poll.Checked||r.group!=scanGroup||
           !Quiet(false)||monotonic.ElapsedMilliseconds-scanStart>46000){
            CancelScan("补读暂停，请检查聊天位置后再开启轮询");return;
        }
        var v=r.visible;
        if(N(v,"backHome")==1){
            bool moved=N(v,"backPixels")>0;
            if(moved)rounds++;
            recovered+=N(v,"backAdded");
            nav=moved?"已回原位 · 本轮补读 "+N(v,"backAdded")+" 条":"未检测到上移，继续只读轮询";
            if(N(v,"backAdvanced")==1)nav="已核实回底 · 正在复核新增消息";
            scanGroup=0;
            next=monotonic.ElapsedMilliseconds+2500;
            return;
        }
        if(!returning&&(N(v,"backMove")==0||scanSteps>=12||N(v,"backPixels")>=1050))
            returning=true;
        if(returning&&scanDown>=scanSteps+1){
            CancelScan("未确认回底，已停止轮询，请手动回到底部");return;
        }
        if(!Wheel(win,r,original,frame,returning?-360:360)){
            CancelScan("补读中断，请核对位置后再开启轮询");return;
        }
        if(returning)scanDown++;else scanSteps++;
        nav=returning?"补读后正在核对原位置":"正在核对上屏重叠区域";
    }

    static bool Idle(){
        var info=new InputInfo{Size=(uint)Marshal.SizeOf(typeof(InputInfo))};
        return GetLastInputInfo(ref info)&&unchecked((uint)Environment.TickCount-info.Time)>=4500;
    }

    // WCA9 stays inside this desktop session. Transmit only the selected WeCom
    // client, never a copy of the desktop. The reader finds safe OCR bounds locally.
    static byte[] Packet(Bitmap bmp,int dpi){
        int stride=checked(4*bmp.Width);
        var bytes=new byte[checked(16+stride*bmp.Height)];
        var header=new int[]{0x39414357,bmp.Width,bmp.Height,dpi};
        Buffer.BlockCopy(header,0,bytes,0,16);
        var locked=bmp.LockBits(new Rectangle(0,0,bmp.Width,bmp.Height),
            System.Drawing.Imaging.ImageLockMode.ReadOnly,System.Drawing.Imaging.PixelFormat.Format32bppRgb);
        try{
            if(locked.Stride==stride)Marshal.Copy(locked.Scan0,bytes,16,bytes.Length-16);
            else for(int row=0;row<bmp.Height;row++)
                Marshal.Copy(IntPtr.Add(locked.Scan0,row*locked.Stride),bytes,16+row*stride,stride);
        }finally{bmp.UnlockBits(locked);}
        return bytes;
    }
    static bool ValidBounds(int[] b,Bitmap bmp){
        return b!=null&&b.Length==4&&b[0]>=0&&b[1]>=0&&b[2]<=bmp.Width&&b[3]<=bmp.Height
              &&b[2]-b[0]>=50&&b[3]-b[1]>=18;
    }
    static bool Matches(Bitmap bmp,byte[] data,int[] bounds){
        if(!ValidBounds(bounds,bmp)||data.Length!=16+4*bmp.Width*bmp.Height)return false;
        var r=Rectangle.FromLTRB(bounds[0],bounds[1],bounds[2],bounds[3]);
        var now=Crop(bmp,r);
        int n=4*r.Width;
        for(int y=0;y<r.Height;y++){
            int start=16+4*((y+r.Top)*bmp.Width+r.Left);
            if(!new ArraySegment<byte>(data,start,n).SequenceEqual(new ArraySegment<byte>(now,y*n,n)))return false;
        }
        return true;
    }
    int width,height,dpi;
    async System.Threading.Tasks.Task<Sample> AdaptiveSample(WeWindow win,int run){
        if(win.Dpi<72||win.Dpi>288||win.W*win.H>16777216||
                win.W*96<620*win.Dpi||win.H*96<480*win.Dpi)return new Sample{state="size"};
        if(handle!=win.Handle||pid!=win.Pid){
            Release();handle=win.Handle;pid=win.Pid;box.Clear();
        }
        if(width!=win.W||height!=win.H||dpi!=win.Dpi){
            width=win.W;height=win.H;dpi=win.Dpi;
            box.Clear();expected=0;next=priorityAt=monotonic.ElapsedMilliseconds+5000;
        }
        if(!win.Same())return new Sample{state="changed"};
        byte[] packet;
        using(var bmp=win.Paint(3)){
            if(bmp==null||!win.Same())return new Sample{state="changed"};
            packet=Packet(bmp,win.Dpi);
        }
        if(child==null)child=Worker(activeMinutes,previewOn);
        if(scanGroup!=0){
            if(!poll.Checked||!Quiet(false)){
                CancelScan("检测到操作，已暂停自动补读和轮询");
                return new Sample{state="changed"};
            }
            packet[2]=(byte)(returning?'D':'U');packet[3]=(byte)('0'+scanGroup);
        }
        var job=Ask(child,packet);
        if(await System.Threading.Tasks.Task.WhenAny(job,System.Threading.Tasks.Task.Delay(45000))!=job)
            throw new TimeoutException();
        var r=await job;
        if(run!=epoch||quitting||!win.Same())return new Sample{state="changed"};
        if(r.state!="pending")return r;
        if(!EnabledGroup(r.group)){Release();return new Sample{state="title"};}
        using(var now=win.Paint(3)){
            if(!Matches(now,packet,r.titleBox)||!win.Same()||!allowed())
                return new Sample{state="changed"};
        }
        var commit=Ask(child,new byte[]{89});
        if(await System.Threading.Tasks.Task.WhenAny(commit,System.Threading.Tasks.Task.Delay(8000))!=commit)
            throw new TimeoutException();
        var result=await commit;
        if(result.state=="storage")return result;
        if(run!=epoch||quitting||!win.Same()||result.group!=r.group)
            return new Sample{state="changed"};
        using(var now=win.Paint(3)){
            if(!Matches(now,packet,r.titleBox)||!win.Same())return new Sample{state="changed"};
            Navigate(win,result,packet,now);
        }
        return result;
    }

    // Both messages address only the same verified WXWork child. Never touch global input.
    static bool SelectLabel(WeWindow window,int x,int y){
        if(x<0||x>=window.W||y<0||y>=window.H||!window.Same()||!Idle())return false;
        var pt=new Point(x,y);
        if(!ClientToScreen(window.Handle,ref pt))return false;
        var recipient=WindowFromPoint(pt);
        uint process;
        if(recipient==IntPtr.Zero||GetAncestor(recipient,2)!=window.Handle||
           GetWindowThreadProcessId(recipient,out process)==0||process!=window.Pid||
           !ScreenToClient(recipient,ref pt)||pt.X<0||pt.Y<0||pt.X>=window.W||pt.Y>=window.H)return false;
        IntPtr result;
        var coord=new IntPtr((pt.Y<<16)|pt.X);
        if(!window.Same()||!Idle())return false;
        var down=SendMessageTimeout(recipient,0x0201,new IntPtr(1),coord,0x22,400,out result);
        var up=SendMessageTimeout(recipient,0x0202,IntPtr.Zero,coord,0x22,400,out result);
        return down!=IntPtr.Zero&&up!=IntPtr.Zero;
    }

    void StopPolling(string why){
        scanGroup=0;poll.Checked=false;expected=0;nav=why;
    }
    void Navigate(WeWindow win,Sample r,byte[] original,Bitmap currentFrame){
        if(!poll.Checked||stopped||!allowed()||!EnabledGroup(r.group))return;
        if(r.state=="back"){ReadOlder(win,r,original,currentFrame);return;}
        if(scanGroup!=0){CancelScan("补读位置已变化，已停轮询");return;}
        long now=monotonic.ElapsedMilliseconds;
        if(expected!=0){
            if(r.group==expected){
                expected=0;confirmed++;next=now+Interval*1000;priorityAt=now+5000;nav="已核实切换 · "+confirmed+" 次";
            }else if(now>deadline)StopPolling("切换未确认，已停止轮询");
            return;
        }
        if(r.state=="checking"||r.state=="blind")return;
        bool urgent=r.badge==r.targetGroup&&r.targetGroup>0&&N(r.visible,"priority")==1;
        if(!urgent&&r.canScan&&now>=next&&now>=scannedAt[r.group]&&N(r.visible,"away")==0&&Quiet(true)){
            scanGroup=r.group;scanSteps=1;scanDown=0;returning=false;scanStart=now;
            scannedAt[r.group]=now+60000;
            if(Wheel(win,r,original,currentFrame,360)){
                nav="正在上翻补读，请勿遮挡聊天区";return;
            }
            scanGroup=0;nav="聊天区被遮挡或有变化，跳过补读";
        }
        if(now<(urgent?priorityAt:next))return;
        if(!Idle()){nav="正在操作电脑，暂缓轮询";return;}
        if(!EnabledGroup(r.targetGroup)||r.group==r.targetGroup||!ValidBounds(r.listBox,currentFrame)||r.targetX<=r.listBox[0]+12||r.targetX>=r.listBox[2]-12
           ||r.target<=r.listBox[1]+6||r.target>=r.listBox[3]-10||N(r.visible,"away")!=0
           ||r.listBox[2]>=r.titleBox[0]){
            nav="请保持目标群标题可见，聊天停在底部";return;
        }
        // Compare the complete label area again. A reordered list cancels this action.
        if(!Matches(currentFrame,original,r.listBox)){
            nav="列表有变化，等待稳定";return;
        }
        if(!SelectLabel(win,r.targetX,r.target)){
            nav="未切换，请移开遮挡会话列表的窗口";next=now+4000;return;
        }
        switches++;expected=r.targetGroup;deadline=now+25000;
        r.visible["priorityPick"]=urgent?1:0;
        nav=urgent?"优先查看未读群 · 核对标题中":"正在核对目标群标题";r.local="";
    }

    void RenderText(){
        string text=current;
        if(book!=null&&view.SelectedIndex==book.names.Length+2){
            text=!previewOn?"暂停后勾选「MiMo 预演」，再继续观察。仅生成建议，不发送。":
                (String.IsNullOrEmpty(shownDraft)?"等待核实当前群…":shownDraft);
        }else if(book!=null&&view.SelectedIndex==book.names.Length+1){
            text=String.IsNullOrEmpty(board)?"等待观察，所有判断都不会发送消息。":board;
        }else if(view.SelectedIndex>0){
            if(!EnabledGroup(view.SelectedIndex)){box.Text="此群已停用，历史请点「查群档案」。";return;}
            int n=view.SelectedIndex-1;
            text=histories!=null&&histories.Length>n?histories[n]:"";
            if(string.IsNullOrEmpty(text))text="暂无本机历史记录";
        }
        if(box.Text!=text)box.Text=text;
    }
    void RefreshPane(Sample r){
        shownDraft=(previewOn&&r.group>0&&expected==0&&scanGroup==0&&r.state!="back"&&
            r.state!="checking"&&r.state!="blind"&&r.state!="scroll"&&allowed())?(r.preview??""):"";
        ShowJudgment(r);
        TrackCase(r);
        failRow=r.state=="error"?failRow+1:0;
        if(r.group==0){
            if(scanGroup!=0)CancelScan("聊天位置变化，已停止轮询");
            if(r.state=="changed"||r.state=="sizing"||r.state=="size"||r.state=="layout"){
                expected=0;next=monotonic.ElapsedMilliseconds+5000;
                nav="调整窗口后自动重新识别，暂缓切换";
            }else StopPolling("轮询已关闭，等待测试群");
            current=r.local??"";histories=null;extra.Text="";brief=Message(r.state);stats.Text="";
        }else{
            var v=r.visible;
            current=r.local??"";histories=r.histories;
            if(v!=null){
                v["rounds"]=rounds;v["recovered"]=recovered;v["missed"]=missed;v["scan"]=scanGroup;
                v["switches"]=switches;v["confirmed"]=confirmed;v["poll"]=poll.Checked?1:0;
            }
            int holes=book.enabled.Sum(n=>N(v,"holes"+n));
            if(r.state!="back")stats.Text=String.Format("可见 {0} 条    收 {1}    发 {2}    昵称 {3} 条    未识别 {4} 条\r\n本机新增 {5}    待核对 {6}    未衔接 {7} 段    已接回 {8} 段",
              N(v,"count"),N(v,"in"),N(v,"out"),N(v,"named"),N(v,"senderUnknown"),
              book.enabled.Sum(n=>N(v,"total"+n)),book.enabled.Sum(n=>N(v,"pending"+n)),holes,book.enabled.Sum(n=>N(v,"fix"+n)));
            if(N(v,"resolved")>0)status.Text="补读已衔接，请核对历史";
            if(N(v,"holes")>0&&r.state=="idle")status.Text="历史有未衔接记录 · 当前问题单独判断";
            if(N(v,"tailHold")!=0)status.Text=N(v,"tailHold")==2?"请核对最新消息的款号":"请核对最新气泡的完整正文";
            if(N(v,"restored")>0)status.Text="已恢复本机记录";
            brief=GroupLabel(r.group)+"  ·  "+(poll.Checked?"多群轮询":"只读观察");
            extra.Text=String.Format("{0} × {1}    切换 {2} 次   回位 {3} 次   补读 {4} 条   启用 {5} 群",
                 N(v,"width"),N(v,"height"),confirmed,rounds,recovered,book.enabled.Length);
        }
        flags.Text=nav;
        RenderText();report(brief);
    }
    void EndSession(){
        ResetCases();
        previewOn=false;previewOpt.Enabled=true;shownDraft="";
        judgment.Text="观察已暂停";board="";previousDecision="";
        elapsed.Stop();StopPolling("");histories=null;current="";view.SelectedIndex=0;box.Clear();
        if(held){gate.ReleaseMutex();gate.Dispose();held=false;}
        flags.Text="轮询已关闭";extra.Text="";poll.Enabled=false;
        if(failRow>=3)status.Text="多次识别失败，已停读";
        report("未运行");
    }
    public void Block(){CloseArchive();if(!stopped)Halt("blocked");}
    public void Shutdown(){CloseArchive();quitting=true;if(!stopped)Halt("closed");}
    void Toggle(){
        if(!stopped){Halt("paused");return;}
        if(!allowed()){status.Text="请先确认服务在线、已解除暂停";return;}
        gate=new Mutex(false,@"Local\PolarisAutoIMWatch");
        try{held=gate.WaitOne(0);}catch(AbandonedMutexException){held=true;}
        if(!held){gate.Dispose();status.Text="请先结束旧版独立观察";return;}
        if(!LoadGroups(true)){EndSession();status.Text="群配置异常，未开始观察";return;}
        activeMinutes=ruleMinutes;revision=ReadRevision();
        previewOn=previewOpt.Checked;previewOpt.Enabled=false;
        if(previewOn)view.SelectedIndex=book.names.Length+2;
        notice.Text=(previewOn?"预演已开启 · 只展示建议，不发送。":"预演关闭 · 仅在本机判断。")+"无人接待 "+activeMinutes+" 分钟后复核。\r\n仅限三个测试群。共享包括当前问题、昵称、款号与建议。";
        failRow=0;poll.Enabled=book.enabled.Length>=2;next=0;Run();
    }
    public Watch(Action back,Action<string> feedback,Func<bool> guard){
        report=feedback;allowed=guard;stopped=true;
        TopLevel=false;FormBorderStyle=FormBorderStyle.None;Dock=DockStyle.Fill;
        SuspendLayout();AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;
        ClientSize=new Size(540,628);BackColor=Color.FromArgb(241,246,247);
        ForeColor=Color.FromArgb(24,51,65);Font=new Font("Microsoft YaHei UI",9.5f);
        var backBtn=new Button{Text="‹  返回首页",FlatStyle=FlatStyle.Flat,BackColor=Color.White};
        backBtn.SetBounds(20,13,108,34);backBtn.FlatAppearance.BorderSize=0;
        backBtn.Click+=(s,e)=>back();
        var title=new Label{Text="企业微信  ·  只读",Font=new Font(Font.FontFamily,14,FontStyle.Bold)};
        title.SetBounds(142,15,180,36);
        var badge=new Label{Text="v0.15.0",ForeColor=Color.Teal};badge.SetBounds(450,21,86,30);
        status.SetBounds(20,62,500,30);status.Text="打开一个测试群后开始观察";
        status.ForeColor=Color.Teal;status.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
        subtitle.SetBounds(20,96,500,28);subtitle.AutoEllipsis=true;
        view.DropDownStyle=ComboBoxStyle.DropDownList;
        view.SetBounds(20,130,272,30);LoadGroups(false);
        view.SelectedIndexChanged+=(s,e)=>RenderText();
        var manage=new Button{Text="群管理",BackColor=Color.White};
        manage.SetBounds(302,127,99,32);manage.Click+=(s,e)=>GroupManager();
        var browse=new Button{Text="查群档案",BackColor=Color.White};
        browse.SetBounds(410,127,110,32);browse.Click+=(s,e)=>BrowseArchive();
        Controls.AddRange(new Control[]{manage,browse});
        judgment.SetBounds(20,307,500,28);judgment.Text="仅判断是否需要回复，不发送消息";
        judgment.Font=new Font(Font.FontFamily,10,FontStyle.Bold);
        Controls.Add(judgment);
        box.SetBounds(20,165,500,133);box.Multiline=true;box.ReadOnly=true;box.BackColor=Color.White;
        box.BorderStyle=BorderStyle.FixedSingle;box.ScrollBars=ScrollBars.Vertical;box.ShortcutsEnabled=false;
        stats.SetBounds(20,342,500,48);stats.Text="观察默认关闭，点击下方按钮启动。";
        extra.SetBounds(20,392,500,26);
        poll.SetBounds(20,427,322,27);poll.Text="开启多群轮询 · 未读优先（会标已读）";
        previewOpt.SetBounds(350,427,170,27);previewOpt.Text="MiMo 预演 · 不发送";
        previewOpt.ForeColor=Color.Teal;Controls.Add(previewOpt);
        poll.Enabled=false;poll.CheckedChanged+=(s,e)=>{
            if(!poll.Checked)scanGroup=0;
            next=priorityAt=monotonic.ElapsedMilliseconds+5000;expected=0;
            flags.Text=nav=poll.Checked?"等待 5 秒空闲后切换，操作电脑时暂缓":"自动切换已关闭";
            last="";prevGroup=-1;
        };
        flags.SetBounds(20,457,500,24);flags.ForeColor=Color.Teal;
        notice.SetBounds(20,488,500,45);notice.ForeColor=Color.DimGray;
        notice.Text="轮询会切群并翻页。勾选预演后仅生成建议，不发送。\r\n共享限三个测试群的当前问题、昵称、款号与建议。";
        pause.Text="开始只读观察";pause.BackColor=Color.Teal;pause.ForeColor=Color.White;
        pause.FlatStyle=FlatStyle.Flat;pause.SetBounds(20,568,500,40);pause.Click+=(s,e)=>Toggle();
        Controls.AddRange(new Control[]{backBtn,title,badge,status,subtitle,view,box,stats,extra,
            poll,flags,notice,pause});
        InitDesk();
        // Embedded WinForms AutoScale may enlarge a multiline TextBox twice.
        // Constrain it after the parent finishes scaling the child form.
        VisibleChanged+=(s,e)=>FitDecisionRow();
        SizeChanged+=(s,e)=>FitDecisionRow();
        ResumeLayout(true);
    }
    void FitDecisionRow(){
        if(!Visible||judgment.Top<=box.Top+50)return;
        int gap=Math.Max(5,ClientSize.Height/75);
        box.Height=Math.Max(50,judgment.Top-box.Top-gap);
        judgment.Width=Math.Max(100,ClientSize.Width-2*judgment.Left);
        if(stats.Top>judgment.Top)judgment.Height=stats.Top-judgment.Top-2;
        if(autoReload.Top>notice.Top)notice.Height=autoReload.Top-notice.Top-2;
        if(view.Top>subtitle.Top)subtitle.Height=view.Top-subtitle.Top-4;
    }
    public static int OfflineCheck(){
        using(var blank=new Bitmap(1080,760,System.Drawing.Imaging.PixelFormat.Format32bppRgb))
        using(var p=Worker()){
            try{
                var job=Ask(p,Packet(blank,96));
                return job.Wait(45000)&&job.Result.state=="layout"?0:1;
            }finally{if(!p.HasExited)p.Kill();}
        }
    }
}
