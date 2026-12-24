#if LAB22
using System;
using System.Drawing;
using System.Linq;
using System.Text;
using System.Globalization;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Windows.Automation;
using System.Windows.Forms;

static class EditorProof {
    public static bool White(string s){
        return !String.IsNullOrEmpty(s) && s.All(c=>{
            var k=Char.GetUnicodeCategory(c);
            return k==UnicodeCategory.SpaceSeparator || k==UnicodeCategory.LineSeparator ||
                k==UnicodeCategory.ParagraphSeparator || "\r\n\t\u200B\uFEFF".Contains(c);
        });
    }
    public static bool Clear(string original,Func<string> read,Func<bool> recheck,Func<bool> replace){
        return White(original)&&read()==original&&recheck()&&replace()&&read()=="";
    }
    public static bool Stable(string before,string after,IntPtr focus,IntPtr current,
                              string ticket,string latest,uint tick,uint input,bool composing,bool objects){
        return White(before)&&before==after&&focus!=IntPtr.Zero&&focus==current&&ticket==latest&&
               tick==input&&!composing&&!objects;
    }
}

sealed partial class Observer {
    [DllImport("imm32.dll")] static extern IntPtr ImmGetContext(IntPtr h);
    [DllImport("imm32.dll")] static extern bool ImmReleaseContext(IntPtr h,IntPtr context);
    [DllImport("imm32.dll")] static extern int ImmGetCompositionStringW(IntPtr context,uint index,IntPtr data,uint length);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Rectangle rect);
    [DllImport("user32.dll",EntryPoint="SendMessageTimeoutW",CharSet=CharSet.Unicode)]
    static extern IntPtr ReadEdit(IntPtr h,uint op,IntPtr size,StringBuilder value,uint flags,uint timeout,out IntPtr result);
    [DllImport("user32.dll")] static extern int CountClipboardFormats();
    [DllImport("user32.dll")] static extern IntPtr GetClipboardOwner();
    [DllImport("user32.dll")] static extern bool IsWindowUnicode(IntPtr h);

    static bool Composing(IntPtr h){
        var context=ImmGetContext(h);
        if(context==IntPtr.Zero)return true;
        try{
            int size=ImmGetCompositionStringW(context,8,IntPtr.Zero,0);
            return size!=0&&size!=-1; // IMM_ERROR_NODATA
        }finally{ImmReleaseContext(h,context);}
    }
    static int EditMessage(IntPtr h,uint op,int a=0,int b=0){
        IntPtr value;
        Require(SendMessageTimeout(h,op,new IntPtr(a),new IntPtr(b),0x22,350,out value)!=IntPtr.Zero,"edit-timeout");
        return unchecked((int)value.ToInt64());
    }
    static string FullText(IntPtr h){
        int n=EditMessage(h,14);
        Require(n>=0&&n<=4096,"edit-size");
        var s=new StringBuilder(n+1);
        IntPtr length;
        Require(ReadEdit(h,13,new IntPtr(n+1),s,0x22,350,out length)!=IntPtr.Zero&&
                length.ToInt64()==n&&s.Length==n&&EditMessage(h,14)==n,"edit-length");
        return s.ToString();
    }
    static bool SelectExact(IntPtr h,string s){
        EditMessage(h,0xB1,0,s.Length);
        return EditMessage(h,0xB0)==(s.Length<<16)&&FullText(h)==s;
    }
    static bool CopyProof(IntPtr h,string s){
        // Only the standard Unicode Edit class is intrinsically plain text.
        // Never overwrite an existing clipboard, including delayed/private formats.
        uint before=GetClipboardSequenceNumber();
        if(!OpenClipboard(IntPtr.Zero))return false;
        try{if(CountClipboardFormats()!=0)return false;}finally{CloseClipboard();}
        if(!SelectExact(h,s)||before!=GetClipboardSequenceNumber())return false;
        EditMessage(h,0x301);
        uint own=GetClipboardSequenceNumber();
        if(own==0||own==before||GetClipboardOwner()!=h)return false;
        try{
            var data=Clipboard.GetDataObject();
            return data!=null&&data.GetFormats(false).All(x=>x==DataFormats.UnicodeText||
                x==DataFormats.Text||x==DataFormats.OemText||x==DataFormats.Locale)&&
                (string)data.GetData(DataFormats.UnicodeText,false)==s&&GetClipboardSequenceNumber()==own&&
                EditMessage(h,0xB0)==(s.Length<<16);
        }finally{ReleaseNoticeText(own);}
    }
    bool EditorIdentity(IntPtr h,Rectangle field,uint tick){
        Rectangle raw;
        if(!Front()||!Quiet()||FocusedControl()!=h||ControlClass(h)!="Edit"||!IsWindowUnicode(h)||
           !GetWindowRect(h,out raw)||Composing(h)||Lab.Tick()!=tick)return false;
        var a=new Point(raw.X,raw.Y);
        var b=new Point(raw.Width,raw.Height); // native RECT stores right and bottom
        if(!ScreenToClient(bound.Handle,ref a)||!ScreenToClient(bound.Handle,ref b))return false;
        var rect=Rectangle.FromLTRB(a.X,a.Y,b.X,b.Y);
        return Rectangle.Inflate(field,24,18).Contains(rect)&&rect.Width>=field.Width*0.8&&
            rect.Height>=field.Height*0.6&&WeWindow.All(true).Single().Handle==bound.Handle;
    }
    // Opaque custom controls never qualify for replacement. An accessible
    // non-empty document is also a veto before the ordinary paste path.
    bool DraftVeto(IntPtr h){
        if(NativeEdit(ControlClass(h)))return EditMessage(h,14)!=0;
        try{
            var el=AutomationElement.FocusedElement;
            if(el==null||el.Current.ProcessId!=bound.Pid||!el.Current.HasKeyboardFocus)return true;
            object pattern;
            if(el.TryGetCurrentPattern(TextPattern.Pattern,out pattern)){
                var range=((TextPattern)pattern).DocumentRange;
                return range.GetChildren().Length!=0||range.GetText(-1)!="";
            }
            if(el.TryGetCurrentPattern(ValuePattern.Pattern,out pattern))
                return ((ValuePattern)pattern).Current.Value!="";
            return true;
        }catch(Exception){return true;}
    }
    string ReadProof(IntPtr h,Rectangle field,uint tick){
        Require(EditorIdentity(h,field,tick),"edit-focus");
        var element=AutomationElement.FocusedElement;
        object pattern;
        string s=null;
        if(element!=null){
            Require(element.Current.NativeWindowHandle==h.ToInt32()&&element.Current.ControlType==ControlType.Edit&&
                    element.Current.HasKeyboardFocus&&!element.Current.IsPassword&&!element.Current.IsOffscreen,"uia-focus");
            if(element.TryGetCurrentPattern(TextPattern.Pattern,out pattern)){
                var range=((TextPattern)pattern).DocumentRange;
                Require(range.GetChildren().Length==0,"edit-object");
                s=range.GetText(-1);
            }else if(element.TryGetCurrentPattern(ValuePattern.Pattern,out pattern)){
                s=((ValuePattern)pattern).Current.Value;
            }
        }
        var native=FullText(h);
        Require(EditorProof.White(native)&&EditorIdentity(h,field,tick),"edit-content");
        if(s==null)Require(CopyProof(h,native),"edit-copy");
        else Require(s==native,"edit-text");
        return native;
    }
    async Task<bool> HealEditor(Frame gate,Bitmap original){
        var h=FocusedControl();
        var tick=Lab.Tick();
        if(unchecked((uint)Environment.TickCount-tick)<3000)return false;
        var field=BoundsOf(gate.entry);
        var header=BoundsOf(gate.title);
        var s=ReadProof(h,field,tick);
        await Task.Delay(300);
        using(var fresh=bound.Paint(3)){
            var second=await Call('H',gate.group,0,fresh);
            if(second.state!="editor"||second.group!=gate.group||BoundsOf(second.entry)!=field||
                BoundsOf(second.title)!=header||!Pixels(original,header).SequenceEqual(Pixels(fresh,header)))return false;
            var next=ReadProof(h,field,tick);
            if(!EditorProof.Stable(s,next,h,FocusedControl(),gate.ticket,second.ticket,tick,Lab.Tick(),Composing(h),false))
                return false;
        }
        CheckObserver();
        using(var last=bound.Paint(3)){
            if(!Pixels(original,header).SequenceEqual(Pixels(last,header))||!EditorIdentity(h,field,tick)||
               !SelectExact(h,s)||!EditorIdentity(h,field,tick)||FullText(h)!=s||
               EditMessage(h,0xB0)!=(s.Length<<16)||Lab.Tick()!=tick||FocusedControl()!=h||!Front())return false;
            IntPtr result;
            if(!EditorProof.Clear(s,()=>FullText(h),
                ()=>!Composing(h)&&EditMessage(h,0xB0)==(s.Length<<16)&&Front()&&FocusedControl()==h&&Lab.Tick()==tick,
                ()=>ReplaceSelection(h,0xC2,new IntPtr(1),"",0x22,350,out result)!=IntPtr.Zero))return false;
        }
        await Task.Delay(120);
        if(!EditorIdentity(h,field,tick)||FullText(h)!="")return false;
        using(var clean=bound.Paint(3))return (await Call('H',gate.group,2,clean)).state=="restored";
    }
    async Task ResolveEditor(Frame gate,Bitmap b,int phase){
        try{if(await HealEditor(gate,b))return;}
        catch(OperationCanceledException){throw;}
        catch(Exception){/* Unknown provider, input change or IME. Preserve the draft. */}
        using(var current=bound.Paint(3)){
            if(current!=null)await Call('H',gate.group,phase,current);
        }
    }
}
#endif
