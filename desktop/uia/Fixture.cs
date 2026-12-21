using System;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Diagnostics;

// Offscreen controls contain only fabricated markers. Never involve a real client.
sealed class Fixture:Form {
 protected override bool ShowWithoutActivation {get{return true;}}
 public Fixture(){
    FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;
    StartPosition=FormStartPosition.Manual;AutoScaleMode=AutoScaleMode.None;
    MinimumSize=new Size(1080,760);
    Bounds=new Rectangle(-5000,-3200,1080,760);
    Add("北极星测试群",330,25);
    Add("北极星只读测试01",355,220);
    Add("北极星只读测试02",355,310);
    Add("北极星只读测试03",50,125);
    Add("北极星只读测试03",330,625);
    Add("北极星只读测试03",930,230);
    Add("北极星只读测试010",355,380);
 }
 void Add(string value,int x,int y){
    var label=new Label{Text=value,AccessibleName=value,AutoSize=false};
    label.SetBounds(x,y,x>=900?120:190,22);Controls.Add(label);
 }
 public async Task<string> CheckSample(){
    var h=Handle;int pid=Process.GetCurrentProcess().Id;
    foreach(int engine in new[]{2,3}){
        var sample=await Task.Run(()=>Probe.Measure(h,pid,engine,true));
        if(!sample.title||sample.hit!=3||!sample.complete)
            return "fixture"+engine+"-"+sample.state+"-"+sample.nodes+"-"+sample.hit;
    }
    Controls[0].Text="北极星测试群2";
    Controls[0].AccessibleName=Controls[0].Text;
    foreach(int engine in new[]{2,3}){
        var sample=await Task.Run(()=>Probe.Measure(h,pid,engine,true));
        if(sample.title||sample.hit!=0||!sample.complete)return "negative"+engine;
    }
    return "ok";
 }
}
