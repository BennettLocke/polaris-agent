// Local operator only. The OCR worker receives pixels, never commands from a remote job.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

sealed partial class Batch02 : StationDesktop {
    [StructLayout(LayoutKind.Sequential)] struct Last {public uint size,tick;}
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref Last info);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int x,y,right,bottom;}
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h,out Rect r);
    IntPtr popup;
    // The dropdown may be a separate owned window omitted by PrintWindow.
    // Verify its placement, process, client size and visible rectangle, then
    // capture only that rectangle in memory. No system-wide input or clipboard.
    IntPtr Overlay(Bitmap frame){
        Require(bound.Dpi==96,"请保持 B 的 100% 缩放。");
        var origin=new Point(0,0);
        Require(ClientToScreen(bound.Handle,ref origin),"窗口位置变化。");
        issue="Q-owner";
        var owner=GetAncestor(WindowFromPoint(new Point(origin.X+175,origin.Y+120)),2);
        uint pid;
        Require(owner!=IntPtr.Zero&&GetWindowThreadProcessId(owner,out pid)!=0&&pid==bound.Pid,
            "搜索浮窗被遮挡。");
        int bottom=Math.Min(380,bound.H-10);
        if(owner!=bound.Handle){
            var pos=new Point(0,0);
            var r=new Rect();
            issue="Q-bounds";
            Require(ClientToScreen(owner,ref pos)&&GetClientRect(owner,out r)&&
                Math.Abs(pos.X-origin.X-76)<=18&&Math.Abs(pos.Y-origin.Y-54)<=18&&
                r.right>=385&&r.right<=445&&r.bottom>=172&&r.bottom<=bound.H-24,
                "未确认搜索浮窗边界。");
            bottom=Math.Min(405,pos.Y-origin.Y+r.bottom-6);
        }
        Rectangle crop=Rectangle.FromLTRB(81,63,367,bottom);
        Require(crop.Height>=150&&crop.Right<bound.W,"浮窗尺寸不符。");
        issue="Q-occluded";
        foreach(int y in Enumerable.Range(0,(crop.Height+7)/8))
            for(int x=crop.Left;x<crop.Right;x+=12){
                var p=new Point(origin.X+x,origin.Y+crop.Top+8*y);
                Require(GetAncestor(WindowFromPoint(p),2)==owner,"搜索浮窗有遮挡。");
            }
        issue="Q-crop";
        using(var g=Graphics.FromImage(frame)){
            g.CopyFromScreen(new Point(origin.X+crop.Left,origin.Y+crop.Top),crop.Location,crop.Size,
                             CopyPixelOperation.SourceCopy);
        }
        issue="Q";
        return owner;
    }
    sealed class Scan {
        public string state {get;set;}
        public int[] title {get;set;}
        public int[] entry {get;set;}
        public int[] guard {get;set;}
        public int x {get;set;}
        public int y {get;set;}
        public int group {get;set;}
        public byte[] heading;
    }
    static uint InputTick(){
        var t=new Last{size=8};
        Require(GetLastInputInfo(ref t),"无法确认输入状态。");
        return t.tick;
    }
    static string Explain(string code){
        switch(code){
            case "title":return "完整群名与本步不符。";
            case "list":return "列表没有唯一的目标群。";
            case "layout":case "size":case "composer":return "企微布局或输入框边界未确认。";
            case "draft":case "not_empty":case "empty":return "输入内容不符合预期，保留原状。";
            case "search":case "narrow":case "no_focus":case "query_busy":return "未确认搜索框为空且可用。";
            case "query":return "搜索框中没有完整匹配的群名。";
            case "multiple":return "搜索结果有同名群。";
            case "anchor":return "搜索前的窗口与当前不一致。";
            case "no_section":case "no_match":case "structure":case "name_count":case "incomplete":return "群聊分类内未找到唯一的完整群名。";
            case "button":return "未核实发送按钮。";
            case "existing":return "已有同编号消息，不再发送。";
            case "failed":return "发现红色提示，停止测试。";
            case "other_bubble":case "no_bubble":return "右侧未核对到本次编号。";
            default:return "本机画面检查未通过。";
        }
    }
    partial void Evidence(Bitmap main,Bitmap panel,int i,char op,string reason);
    partial void Inspecting(int step,char op);
    async Task<Scan> ReadOnce(int step,char op,string expected){
        Check(false);
        Inspecting(step,op);
        issue=op.ToString();
        using(var panel=op=='Q'?new Bitmap(390,405):null)
        using(var b=bound.Paint(3)){
            Require(b!=null,"企微画面不可用。");
            byte[] separate=null;
            if(op=='Q'){
                popup=Overlay(panel);
                separate=Pixels(panel,new Rectangle(Point.Empty,panel.Size));
            }
            int width=b.Width,height=b.Height,dpi=bound.Dpi;
            var data=Pixels(b,new Rectangle(0,0,width,height));
            var proc=worker;
            var io=Task.Run(()=>{
                var writer=new BinaryWriter(proc.StandardInput.BaseStream);
                writer.Write((byte)op);writer.Write((byte)step);
                writer.Write(Encoding.ASCII.GetBytes("WCA9"));writer.Write(width);writer.Write(height);
                writer.Write(dpi);writer.Write(data);
                if(separate!=null){
                    writer.Write(Encoding.ASCII.GetBytes("WCA9"));
                    writer.Write(390);writer.Write(405);writer.Write(96);writer.Write(separate);
                }
                writer.Flush();
                return proc.StandardOutput.ReadLine();
            });
            Require(await Task.WhenAny(io,Task.Delay(OcrTimeout))==io,"本机识别超时。");
            string line=await io;
            Require(line!=null&&line.Length<600,"读取器已退出。");
            var scan=json.Deserialize<Scan>(line);
            Require(scan!=null,"读取器结果不完整。");
            issue=op+"-"+scan.state;
            if(scan.state!=expected)Evidence(b,panel,step,op,scan.state);
            Require(scan.state==expected,Explain(scan.state));
            int group="LSFQK".Contains(op)?BatchPlan.Previous(step):BatchPlan.Target(step);
            Require(scan.group==group,"目标群已变化。");
            Check(false);
            Rectangle head=BoundsOf(scan.title), entry=BoundsOf(scan.entry),guard=BoundsOf(scan.guard);
            scan.heading=Pixels(b,head);
            using(var fresh=op=='Q'?new Bitmap(390,405):null)
            using(var now=bound.Paint(3)){
                issue=op+"-changed";
                if(op=='Q')Require(now!=null&&Overlay(fresh)==popup,"搜索浮窗已变化。");
                Require(now!=null&&scan.heading.SequenceEqual(Pixels(now,head))&&
                    SameEntry(Pixels(b,entry),Pixels(now,entry),entry.Width),"群名或输入框已变化。");
                var prev=Pixels(panel??b,guard);
                var curr=Pixels(fresh??now,guard);
                Require(("EFK".Contains(op)?SameEntry(prev,curr,guard.Width):prev.SequenceEqual(curr)),
                        "目标位置有变化，请检查画面。");
            }
#if LAB17
            if(op=='D')RememberDraft(b,scan);
#endif
            issue="";
            return scan;
        }
    }
    static void Same(Scan a,Scan b){
        Require(a.group==b.group&&a.title.SequenceEqual(b.title)&&a.heading.SequenceEqual(b.heading)
            &&a.entry.SequenceEqual(b.entry),"群名或输入框已变化。");
    }
    void ClickChecked(Scan scan,IntPtr editor,int submitStep){
        Check(false);
        var pt=new Point(scan.x,scan.y);
        Require(BoundsOf(scan.guard).Contains(pt)&&ClientToScreen(bound.Handle,ref pt),"目标位置不符。");
        var h=WindowFromPoint(pt);
        uint pid;
        IntPtr root=scan.state=="result"?popup:bound.Handle;
        Require(h!=IntPtr.Zero&&root!=IntPtr.Zero&&GetAncestor(h,2)==root&&GetWindowThreadProcessId(h,out pid)!=0&&
            pid==bound.Pid&&ScreenToClient(h,ref pt)&&pt.X>=0&&pt.Y>=0&&pt.X<bound.W&&pt.Y<bound.H,
            "企微目标被遮挡，已停止。");
        var pos=new IntPtr((pt.Y<<16)|pt.X);
        Check(false);
        if(submitStep>=0){
            Require(submitStep<BatchPlan.Count&&scan.state=="ready"&&editor!=IntPtr.Zero&&editor==FocusedControl()
                &&scan.group==BatchPlan.Target(submitStep),"发送前检查未通过。");
#if LAB17
            BeforeSubmit(submitStep);
#endif
            plan.Reserve(submitStep);
            Record("reserved");
            Check(true);
            Require(editor==FocusedControl(),"输入焦点已变化。");
#if LAB17
            BeforeSubmit(submitStep);
#endif
        }else Require(new[]{"search_box","result","blank","label"}.Contains(scan.state),"位置不匹配。");
        IntPtr result;
        var down=SendMessageTimeout(h,0x201,new IntPtr(1),pos,0x22,400,out result);
        var up=SendMessageTimeout(h,0x202,IntPtr.Zero,pos,0x22,400,out result);
        Require(down!=IntPtr.Zero&&up!=IntPtr.Zero,"点击结果不明。");
    }
    void TypeFixed(int step,bool search,IntPtr editor){
        string text=search?BatchPlan.Name(BatchPlan.Target(step)):BatchPlan.Marker(step);
        foreach(char c in text){
            Check(false);
            IntPtr result;
            Require(editor==FocusedControl()&&SendMessageTimeout(editor,0x102,new IntPtr((int)c),new IntPtr(1),
                    0x22,400,out result)!=IntPtr.Zero,"输入焦点或内容未确认。");
        }
    }

    async Task Navigate(int i){
        if(i%6<3){
            ShowStep("list","检查列表中的完整群名…");
            var label=await Read(i,'L',"label");
#if LAB16
            Mark(i,"arrived");
#endif
            ClickChecked(label,IntPtr.Zero,-1);
        }else{
#if LAB16
            if(checkpoint==Position(i,"query")){
                await ContinueQuery(i);
                return;
            }
#endif
            ShowStep("search","定位企微搜索框…");
            var search=await Read(i,'S',"search_box");
            ClickChecked(search,IntPtr.Zero,-1);
            await Task.Delay(700);
            var focus=await Read(i,'F',"search_focus");
            Same(search,focus);
            ShowStep("query","搜索群名，核实群聊分类与完整名称…");
#if LAB16
            Mark(i,"query");
#endif
#if LAB17
            Checkpoint(i,"search");
#endif
            TypeFixed(i,true,FocusedControl());
            await Task.Delay(1800);
#if LAB16
            await ChooseMatch(i,search);
#else
            var match=await Read(i,'Q',"result");
            Same(search,match);
            ClickChecked(match,IntPtr.Zero,-1);
#if LAB17
            Checkpoint(i,"moved");
#endif
#endif
        }
        await Task.Delay(1200);
    }
}
