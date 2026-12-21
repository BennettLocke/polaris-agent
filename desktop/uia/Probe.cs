using System;
using System.Drawing;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using FlaUI.Core;
using FlaUI.Core.AutomationElements;
using FlaUI.UIA2;
using FlaUI.UIA3;

sealed class Evidence {
 public int api,nodes,controls,texts,lists,items,headerHits,bodyNodes,eligible,hit,nameHit,valueHit,textHit,legacyHit,pointHit,points,pointBodies,hwndChildren,rootPid,findCount,pointHeaders,pointRoots;
 public bool title,headerView,messageList,complete;
 public string state="pending";
}
static class Probe {
 [DllImport("user32.dll")]static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]static extern bool IsIconic(IntPtr h);
 [DllImport("user32.dll")]static extern bool GetClientRect(IntPtr h,out Rectangle rect);
 [DllImport("user32.dll")]static extern bool ClientToScreen(IntPtr h,ref Point p);
 [DllImport("user32.dll")]static extern uint GetWindowThreadProcessId(IntPtr h,out int pid);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern int GetClassName(IntPtr h,StringBuilder b,int size);
 delegate bool Each(IntPtr h,IntPtr ignore);
 [DllImport("user32.dll")]static extern bool EnumWindows(Each cb,IntPtr arg);
 [DllImport("user32.dll")]static extern bool EnumChildWindows(IntPtr h,Each cb,IntPtr arg);
 [DllImport("user32.dll")]static extern IntPtr WindowFromPoint(Point p);
 [DllImport("user32.dll")]static extern IntPtr GetAncestor(IntPtr h,uint flags);
 [DllImport("user32.dll")]static extern IntPtr OpenInputDesktop(uint flags,bool inherit,uint access);
 [DllImport("user32.dll")]static extern bool CloseDesktop(IntPtr h);
 public static bool Ready(){
    var h=OpenInputDesktop(0,false,1);
    if(h==IntPtr.Zero)return false;
    CloseDesktop(h);return true;
 }
 public static IntPtr Target(out int pid){
    int session=Process.GetCurrentProcess().SessionId;
    var found=new List<IntPtr>();
    var ids=new HashSet<int>(Process.GetProcessesByName("WXWork").Where(p=>p.SessionId==session).Select(p=>p.Id));
    EnumWindows(delegate(IntPtr h,IntPtr z){
        int id;GetWindowThreadProcessId(h,out id);
        if(ids.Contains(id)&&IsWindowVisible(h)&&!IsIconic(h)){
            var name=new StringBuilder(80);GetClassName(h,name,80);
            if(name.ToString()=="WeWorkWindow")found.Add(h);
        }
        return true;
    },IntPtr.Zero);
    pid=0;
    if(found.Count!=1)return IntPtr.Zero;
    GetWindowThreadProcessId(found[0],out pid);
    return found[0];
 }
 static string Compact(string s){
    return Regex.Replace((s??"").Normalize(NormalizationForm.FormKC),@"\s+","");
 }
 static int Markers(string s){
    if(s==null||s.Length>4096)return 0;
    int found=0;
    foreach(Match m in Regex.Matches(Compact(s),@"北极星只读测试0([123])(?![0-9])")){
        found|=1<<(m.Groups[1].Value[0]-'1');
    }
    return found;
 }
 static IEnumerable<AutomationElement> Walk(ITreeWalker view,AutomationElement root,int depth){
    if(depth>=48)throw new TimeoutException();
    for(var el=view.GetFirstChild(root);el!=null;el=view.GetNextSibling(el)){
       yield return el;
       foreach(var child in Walk(view,el,depth+1))yield return child;
    }
 }
 static T Read<T>(Func<T> fn){
    try{return fn();}catch(Exception){return default(T);}
 }
 static bool In(Rectangle r,Rectangle area){
    return r.Width>0&&r.Height>0&&area.Contains(r.X+r.Width/2,r.Y+r.Height/2)
        && r.Left>=area.Left-8 && r.Right<=area.Right+8 && r.Top>=area.Top-7 && r.Bottom<=area.Bottom+7;
 }
 // A hard bound around B's validated conversation area, excluding sidebar, members and draft.
 static readonly Rectangle Header=new Rectangle(310,0,608,78);
 static readonly Rectangle Body=new Rectangle(310,80,609,470);
 static int Values(AutomationElement el,Evidence e,bool header,bool point){
    if(Read(()=>el.Properties.IsPassword.ValueOrDefault))return 0;
    string name=Read(()=>el.Name);
    string value=Read(()=>el.Patterns.Value.PatternOrDefault.Value.ValueOrDefault);
    string text=Read(()=>el.Patterns.Text.PatternOrDefault.DocumentRange.GetText(4096));
    string legacy=Read(()=>el.Patterns.LegacyIAccessible.PatternOrDefault.Value.ValueOrDefault);
    string legacyName=Read(()=>el.Patterns.LegacyIAccessible.PatternOrDefault.Name.ValueOrDefault);
    if(header){
        if(name=="chat_head_view")e.headerView=true;
        if(new[]{name,value,text,legacy,legacyName}.Any(s=>Regex.IsMatch(Compact(s),@"^北极星测试群(?:\(\d{1,4}\))?$"))){
            e.title=true;e.headerHits++;
        }
        return 0;
    }
    if(!e.title)return 0;
    if(name=="消息")e.messageList=true;
    int a=Markers(name),b=Markers(value),c=Markers(text),d=Markers(legacy)|Markers(legacyName);
    e.nameHit|=a;e.valueHit|=b;e.textHit|=c;e.legacyHit|=d;
    if(point)e.pointHit|=a|b|c|d;
    return a|b|c|d;
 }
 public static Evidence Measure(IntPtr hwnd,int pid,int api,bool fixture){
    var e=new Evidence{api=api};
    try{
      Rectangle size;Point origin=Point.Empty;int current;
      if(hwnd==IntPtr.Zero||GetWindowThreadProcessId(hwnd,out current)==0||current!=pid||!GetClientRect(hwnd,out size)||!ClientToScreen(hwnd,ref origin)){
         e.state="missing";return e;
      }
      if(!fixture && (!Ready()||!IsWindowVisible(hwnd)||IsIconic(hwnd))){e.state="hidden";return e;}
      if(!fixture&&(size.Width!=1080||size.Height!=760)){e.state="resize";return e;}
      EnumChildWindows(hwnd,delegate(IntPtr h,IntPtr arg){e.hwndChildren++;return true;},IntPtr.Zero);
      using(AutomationBase ui=api==3?(AutomationBase)new UIA3Automation():new UIA2Automation()){
        var root=ui.FromHandle(hwnd);
        e.rootPid=Read(()=>root.Properties.ProcessId.ValueOrDefault);
        var timer=Stopwatch.StartNew();
        var body=new List<AutomationElement>();
        var head=new List<AutomationElement>();
        var views=new[]{ui.TreeWalkerFactory.GetRawViewWalker(),ui.TreeWalkerFactory.GetControlViewWalker()};
        for(int v=0;v<=views.Length;v++){
            if(v==2&&e.nodes+e.controls>0)continue;
            IEnumerable<AutomationElement> children=v<2?Walk(views[v],root,0):root.FindAllDescendants();
            foreach(var el in children){
                if(v==2)e.findCount++;
                if(v==0)e.nodes++;else e.controls++;
                if(e.nodes+e.controls>3500||timer.ElapsedMilliseconds>18000)throw new TimeoutException();
                if(v==1 && e.nodes>0)continue;
                if(Read(()=>el.Properties.ProcessId.ValueOrDefault)!=pid)continue;
                var r=Read(()=>el.BoundingRectangle);
                r.Offset(-origin.X,-origin.Y);
                var type=Read(()=>el.ControlType.ToString());
                if(type=="Text")e.texts++;
                if(type=="List")e.lists++;
                if(type=="ListItem")e.items++;
                if(!fixture && Read(()=>el.IsOffscreen))continue;
                if(In(r,Header)){head.Add(el);continue;}
                if(!In(r,Body))continue;
                e.bodyNodes++;
                if(type!="Edit")body.Add(el);
            }
        }
        foreach(var el in head)Values(el,e,true,false);
        // UIA point queries can discover providers that don't enumerate children.
        // No clicks, mouse movement or keyboard input.
        if(!fixture){
           foreach(var q in new[]{new Point(360,38),new Point(398,38),new Point(348,169),new Point(386,271),new Point(391,331),new Point(388,390),new Point(411,460)}){
              var p=new Point(q.X+origin.X,q.Y+origin.Y);
              if(GetAncestor(WindowFromPoint(p),2)!=hwnd)continue;
              var el=Read(()=>ui.FromPoint(p));
              if(el==null||Read(()=>el.Properties.ProcessId.ValueOrDefault)!=pid)continue;
              e.points++;
              var r=Read(()=>el.BoundingRectangle);r.Offset(-origin.X,-origin.Y);
              if(r.Width>=size.Width-4 && r.Height>=size.Height-4)e.pointRoots++;
              if(In(r,Header)){e.pointHeaders++;Values(el,e,true,true);}
              else if(In(r,Body)&&Read(()=>el.ControlType.ToString())!="Edit"){
                 e.pointBodies++;
                 e.hit|=Values(el,e,false,true);
              }
           }
        }
        e.eligible=body.Count;
        if(e.title){
           foreach(var el in body){
             if(timer.ElapsedMilliseconds>23000)throw new TimeoutException();
             e.hit|=Values(el,e,false,false);
           }
           if(!fixture&&!head.Any(x=>ValuesHeader(x))&&head.Count>0){e.hit=0;e.state="changed";return e;}
        }
        e.complete=true;
        e.state=!e.title?"no-title":e.hit==0?"no-markers":(e.hit&3)==3?"both":"partial";
      }
    }catch(Exception ex){e.state="error-"+ex.GetType().Name;}
    return e;
 }
 static bool ValuesHeader(AutomationElement el){var check=new Evidence();Values(el,check,true,false);return check.title;}
}
