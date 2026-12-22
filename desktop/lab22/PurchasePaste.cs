#if LAB22
using System;
using System.Linq;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Windows.Forms;

sealed partial class Observer {
    [System.Runtime.InteropServices.DllImport("user32.dll")]
    static extern uint GetClipboardSequenceNumber();

    [System.Runtime.InteropServices.DllImport("user32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
    static extern int GetClassName(IntPtr hwnd,System.Text.StringBuilder name,int max);
    [System.Runtime.InteropServices.DllImport("user32.dll",EntryPoint="SendMessageTimeoutW",ExactSpelling=true,
        CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
    static extern IntPtr ReplaceSelection(IntPtr hwnd,uint op,IntPtr w,string value,uint flags,uint timeout,out IntPtr result);
    static string ControlClass(IntPtr editor){
        var s=new System.Text.StringBuilder(128);
        return GetClassName(editor,s,s.Capacity)>0?s.ToString():"";
    }
    static bool NativeEdit(string c){
        return new[]{"Edit","RichEdit","RichEdit20W","RICHEDIT50W","RichEditD2DPT","RichEditD2D"}.Contains(c,StringComparer.OrdinalIgnoreCase);
    }
    [DllImport("user32.dll")] static extern bool OpenClipboard(IntPtr owner);
    [DllImport("user32.dll")] static extern bool CloseClipboard();
    [DllImport("user32.dll")] static extern bool EmptyClipboard();

    // B is a dedicated station. Probe availability without reading, rendering
    // or retaining any previous clipboard data. Never reserve a job while busy.
    bool NoticeInputReady(){
        if(NativeEdit(ControlClass(FocusedControl())))return true;
        if(!OpenClipboard(IntPtr.Zero))return false;
        return CloseClipboard();
    }
    static void ReleaseNoticeText(uint own){
        // Never erase a later copy. Check ownership under the same lock used
        // for cleanup. Failure to clean up must not interrupt draft validation.
        if(own==0||!OpenClipboard(IntPtr.Zero))return;
        try{
            if(own==GetClipboardSequenceNumber())EmptyClipboard();
        }finally{CloseClipboard();}
    }
    // WeWorkWindow owns a custom editor; WM_PASTE on that top-level window is ignored.
    // Windows INPUT has a union whose largest member is MOUSEINPUT (24/32 bytes).
    [StructLayout(LayoutKind.Sequential)] struct Stroke {
        public uint type;
        public Keyboard key;
        public Stroke(ushort vk,bool up,uint time){
            type=1;
            key=new Keyboard{vk=vk,flags=up?2U:0U,time=time};
        }
    }
    [StructLayout(LayoutKind.Sequential)] struct Keyboard {
        public ushort vk,scan;
        public uint flags,time;
        public UIntPtr extra,padding;
    }
    [DllImport("user32.dll")]static extern uint SendInput(uint count,Stroke[] keys,int size);
    static Stroke[] PasteKeys(uint time){
        return new[]{new Stroke(17,false,time),new Stroke(86,false,time),new Stroke(86,true,time),new Stroke(17,true,time)};
    }
    static bool CheckPasteKeys(){
        var keys=PasteKeys(47);
        return Marshal.SizeOf(typeof(Stroke))==(IntPtr.Size==8?40:28) &&
            keys.All(k=>k.type==1&&k.key.time==47&&k.key.scan==0) &&
            keys.Select(k=>(int)k.key.vk).SequenceEqual(new[]{17,86,86,17})&&
            keys.Select(k=>k.key.flags).SequenceEqual(new uint[]{0,0,2,2});
    }
    async Task PasteCustomEditor(IntPtr editor,uint sequence){
        Require(editor==bound.Handle && ControlClass(editor)=="WeWorkWindow" && CheckPasteKeys(),"custom");
        using(var img=bound.Paint(3))Require(Same(img),"changed");
        CheckObserver();
        uint before=Lab.Tick();
        var position=Cursor.Position;
        CheckNow();
        Require(GetAsyncKeyState(86)>=0 && editor==FocusedControl() && sequence==GetClipboardSequenceNumber() &&
            before==Lab.Tick() && Front(),"paste-focus");
        uint when=unchecked((uint)Environment.TickCount);
        Require(when!=0&&when!=before,"paste-time");
        var chord=PasteKeys(when);
        Require(SendInput(4,chord,Marshal.SizeOf(typeof(Stroke)))==4,"paste-keys");
        await Task.Delay(400);
        Require(Front()&&editor==FocusedControl()&&sequence==GetClipboardSequenceNumber()
            &&GetAsyncKeyState(86)>=0&&GetAsyncKeyState(17)>=0,"paste-focus");
        Require(guard.Pasted(before,when,Lab.Tick(),position,Cursor.Position,Now),"paste-input");
        CheckNow();
    }
    string cleaned="";
    async Task EditChord(IntPtr editor,ushort key,bool ctrl){
        CheckNow();
        var start=Cursor.Position;
        uint tick=Lab.Tick(),when=unchecked((uint)Environment.TickCount);
        var keys=ctrl?new[]{new Stroke(17,false,when),new Stroke(key,false,when),new Stroke(key,true,when),new Stroke(17,true,when)}
                     :new[]{new Stroke(key,false,when),new Stroke(key,true,when)};
        Require(editor==FocusedControl()&&GetAsyncKeyState(key)>=0&&tick==Lab.Tick()&&Front()&&tick!=when,"clean-focus");
        Require(SendInput((uint)keys.Length,keys,Marshal.SizeOf(typeof(Stroke)))==keys.Length,"clean-input");
        await Task.Delay(280);
        Require(editor==FocusedControl()&&Front()&&guard.Pasted(tick,when,Lab.Tick(),start,Cursor.Position,Now),"clean-guard");
        CheckNow();
    }
    async Task CleanNotice(Frame v){
        if(!(v.source==7?PurchaseFormat.CenterCard(v.reply,v.group):PurchaseFormat.ForRoom(v.reply,v.group))||!v.reply.Contains("\n")||
            !System.Text.RegularExpressions.Regex.IsMatch(v.ticket??"","^[a-f0-9]{32}$")||
            !ledger.Used(v.group,v.ticket)||cleaned==v.ticket)return;
        CheckObserver();CheckNow();
        Lab.Log("recovery29",new{at=Lab.Now,action="draft-check",g=v.group});
        using(var b=bound.Paint(3)){
            ChatSame(b);
        }
        Press(new System.Drawing.Point(entry.Left+28,entry.Top+16),entry,IntPtr.Zero);
        await Task.Delay(300);CheckNow();
        var editor=FocusedControl();
        Require(editor==bound.Handle&&ControlClass(editor)=="WeWorkWindow","clean-window");
        using(var b=bound.Paint(3))ChatSame(b);
        await EditChord(editor,65,true);
        uint before=GetClipboardSequenceNumber();
        await EditChord(editor,67,true);
        uint copied=GetClipboardSequenceNumber();
        Require(copied!=0&&copied!=before,"clean-copy");
        try{
            if(!Clipboard.ContainsText()||Clipboard.ContainsFileDropList()||Clipboard.ContainsImage()||
               Clipboard.GetText().Replace("\r\n","\n")!=v.reply){
                cleaned=v.ticket;
                Lab.Log("recovery29",new{at=Lab.Now,action="draft-mismatch",g=v.group});
                return;
            }
            using(var b=bound.Paint(3))ChatSame(b);
            CheckObserver();CheckNow();
            Require(GetClipboardSequenceNumber()==copied,"clean-changed");
            await EditChord(editor,46,false);
            cleaned=v.ticket;
            Lab.Log("recovery29",new{at=Lab.Now,action="draft-cleared",g=v.group,id=v.ticket.Substring(0,12)});
#if UNIFIED
            // No click was attempted. Keep the permanent per-task ledger.
            if(System.IO.File.Exists(Service28.Pending))System.IO.File.Delete(Service28.Pending);
#endif
            Update("standby","已清除失效通知草稿，等待空输入框复核");
        }finally{ReleaseNoticeText(copied);}
    }
    // Paste a single verified block. Never type CR/LF or simulate the Enter key.
    async Task PasteNotice(IntPtr editor,string text,int source){
        Require((source==7?PurchaseFormat.CenterCard(text,active):PurchaseFormat.ForRoom(text,active))&&text.Contains("\n")&&editor!=IntPtr.Zero,"format");
        var type=ControlClass(editor);
        Require(type.Length>0,"focus");
        string block=text.Replace("\n","\r\n");
        CheckNow();
        Require(editor==FocusedControl(),"focus");
        if(NativeEdit(type)){
            // Standard Win32 edits support a single multi-line insertion without changing the clipboard.
            IntPtr len,ignored;
            Require(SendMessageTimeout(editor,0x000E,IntPtr.Zero,IntPtr.Zero,0x22,400,out len)!=IntPtr.Zero &&
                len==IntPtr.Zero && editor==FocusedControl(),"not-empty");
            Require(ReplaceSelection(editor,0x00c2,new IntPtr(1),block,0x22,500,out ignored)!=IntPtr.Zero,"edit");
            return;
        }
        uint own=0;
        try{
            uint before=GetClipboardSequenceNumber();
            CheckNow();
            Require(editor==FocusedControl()&&before==GetClipboardSequenceNumber(),"focus");
            Clipboard.SetText(block,TextDataFormat.UnicodeText);
            own=GetClipboardSequenceNumber();
            CheckNow();
            Require(own!=0&&editor==FocusedControl()&&Clipboard.GetText()==block&&own==GetClipboardSequenceNumber(),"clip-changed");
            if(type=="WeWorkWindow" && editor==bound.Handle){
                await PasteCustomEditor(editor,own);
            }else{
                IntPtr result;
                Require(SendMessageTimeout(editor,0x0302,IntPtr.Zero,IntPtr.Zero,0x22,500,out result)!=IntPtr.Zero,"paste");
            }
        }catch(System.Runtime.InteropServices.ExternalException){throw new InvalidOperationException("clipboard");}
        finally{
            ReleaseNoticeText(own);
        }
    }
}
#endif
