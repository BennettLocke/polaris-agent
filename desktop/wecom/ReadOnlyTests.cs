using System;
using System.Linq;
using System.Collections.Generic;
class ReadOnlyTests {
 static int total;
 static void Check(bool yes,string label){if(!yes)throw new Exception(label);total++;}
 static void Main(){
  Check(!Guard.ContentWindow("PerryShadowWnd"),"exclude WXWork visual shadow");
  Check(Guard.ContentWindow("WeWorkWindow"),"keep chat window");
  Check(Guard.Title("北 极 星 测 试 群（ 5 ）"),"title and count");
  Check(Guard.Title("北极星测试群"),"title exact");
  foreach(var bad in new[]{"北极星测试群2","北极星测试群-新","北极星测试群（客户）","关于北极星测试群","北极星测试群(2)今天","北极星测试群…",""})Check(!Guard.Title(bad),"bad title "+bad);
  Check(Guard.Test("北 极 星 只 读 测 试 ０ １")==1,"test marker");
  Check(Guard.Test("回复 北极星只读测试01")==0,"quote");
  Check(Guard.Test("北极星只读测试010")==0,"partial");
  var w=new Watch();
  var a=new[]{"历史","北极星只读测试01"};
  Check(!w.Sample(1,true,new[]{"其它"}).Any()&&!w.Bound,"no marker");
  Check(!w.Sample(1,false,a).Any()&&!w.Bound,"wrong chat");
  Check(!w.Sample(1,true,a).Any()&&!w.Bound,"require stable");
  Check(!w.Sample(1,true,a).Any()&&w.Bound,"seed no replay");
  Check(!w.Sample(1,true,a).Any(),"no duplicate");
  var b=new[]{"北极星只读测试01","北极星只读测试02"};
  Check(!w.Sample(1,true,b).Any(),"confirm stable");
  Check(w.Sample(1,true,b).SequenceEqual(new[]{"北极星只读测试02"}),"scroll append");
  Check(!w.Sample(1,true,b).Any(),"repeat");
  var c=new[]{"北极星只读测试01","北极星只读测试02","北极星只读测试02"};
  w.Sample(1,true,c); Check(w.Sample(1,true,c).Count==1,"identical bubble");
  Check(!w.Sample(2,true,b).Any()&&!w.Bound,"changed window");
  w.Sample(2,true,b);w.Sample(2,true,b);Check(w.Bound,"revalidate");
  w.Sample(2,false,b);Check(!w.Bound&&!w.Visible.Any(),"erase");
  w.Sample(2,true,b);w.Sample(2,true,b);
  var jump=new[]{"异群内容"};w.Sample(2,true,jump);
  Check(!w.Sample(2,true,jump).Any()&&!w.Bound,"alignment lost");
  Console.WriteLine("OK "+total+" observations");
 }
}
