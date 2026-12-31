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
        if(own==0)return;
        for(int i=0;i<4;i++){
            if(i>0)System.Threading.Thread.Sleep(20*i);
            if(!OpenClipboard(IntPtr.Zero))continue;
            try{
                if(own!=GetClipboardSequenceNumber()||EmptyClipboard())return;
            }finally{CloseClipboard();}
        }
    }
    // WeWorkWindow owns a custom editor; WM_PASTE on that top-level window is ignored.
    static Stroke[] PasteKeys(uint time){
        return new[]{new Stroke(17,false,time),new Stroke(86,false,time),new Stroke(86,true,time),new Stroke(17,true,time)};
    }
    static bool CheckPasteKeys(){
        var keys=PasteKeys(47);
        return MissingUps(keys,1).Select(k=>k.key.vk).SequenceEqual(new ushort[]{17})&&
            MissingUps(keys,2).Select(k=>k.key.vk).SequenceEqual(new ushort[]{86,17})&&
            MissingUps(keys,3).Select(k=>k.key.vk).SequenceEqual(new ushort[]{17})&&
            MissingUps(keys,4).Length==0&&Marshal.SizeOf(typeof(Stroke))==(IntPtr.Size==8?40:28) &&
            keys.All(k=>k.type==1&&k.key.time==47&&k.key.scan==0) &&
            keys.Select(k=>(int)k.key.vk).SequenceEqual(new[]{17,86,86,17})&&
            keys.Select(k=>k.key.flags).SequenceEqual(new uint[]{0,0,2,2});
    }
    async Task PasteCustomEditor(IntPtr editor,uint sequence,int source){
        Require(editor==bound.Handle && ControlClass(editor)=="WeWorkWindow" && CheckPasteKeys(),"custom");
        using(var img=bound.Paint(3))Require(Same(img,source==6||source==9),"changed");
        CheckObserver();
        uint before=Lab.Tick();
        var position=Cursor.Position;
        CheckNow();
        Require(GetAsyncKeyState(86)>=0 && editor==FocusedControl() && sequence==GetClipboardSequenceNumber() &&
            before==Lab.Tick() && Front(),"paste-focus");
        uint when=unchecked((uint)Environment.TickCount);
        Require(when!=0&&when!=before,"paste-time");
        var chord=PasteKeys(when);
        uint written=SendInput(4,chord,Marshal.SizeOf(typeof(Stroke)));
        ReleasePartial(chord,written);
        Require(written==4,"paste-keys");
        await Task.Delay(400);
        Require(Front()&&editor==FocusedControl()&&sequence==GetClipboardSequenceNumber()
            &&GetAsyncKeyState(86)>=0&&GetAsyncKeyState(17)>=0,"paste-focus");
        // The chord completed. Release the clipboard before waiting; never paste again.
        // AutoReply waits for quiet and checks the resulting draft via D before the grant.
        if(!guard.RecordSyntheticInput(before,when,Lab.Tick(),position,Cursor.Position,Now,"paste"))
            Quiet();
        else CheckNow();
    }
    // Paste a single verified block. Never type CR/LF or simulate the Enter key.
    async Task PasteNotice(IntPtr editor,string text,int source){
        Require((source==9?PurchaseFormat.ChannelReply(text,active):source==8?PurchaseFormat.WorkReminder(text,active):source==7?PurchaseFormat.CenterCard(text,active):PurchaseFormat.ForRoom(text,active))&&text.Contains("\n")&&editor!=IntPtr.Zero,"format");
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
                await PasteCustomEditor(editor,own,source);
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
