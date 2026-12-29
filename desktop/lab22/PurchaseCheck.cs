using System;
using System.Drawing;
using System.Windows.Forms;
using System.Linq;
using System.IO;
using Row=System.Collections.Generic.Dictionary<string,object>;
using PD=PurchaseData;

sealed partial class PurchaseDesk {
    internal static int Check(bool capture) {
        try{
            string checklist="【今日待打印快递清单】（试发）\n清单不全，第 1 页可见 1 笔，分页总数待核对\n仅列待打及待核项，最多 15 行\nB001 坑涧肉桂-SJ00900;100个;55MM×150MM × 1（快递单未打）\n上次更新：2026-12-29 10:00\n请人工核对千牛页面";
            if(!PurchaseFormat.WorkReminder(checklist,1)||PurchaseFormat.WorkReminder(checklist,4)||
               PurchaseFormat.WorkReminder(checklist.Replace("坑涧肉桂","买家姓名"),1)||
               PurchaseFormat.WorkReminder(checklist+"\n另发",1))return 52;
            foreach(string spec in new[]{"喜悦 半斤-卡其色","纯色泡袋 170mm × 2","【礼盒】[A款]（茶）·50%+1"}){
                if(!PurchaseFormat.WorkReminder(checklist.Replace("坑涧肉桂-SJ00900;100个;55MM×150MM",spec),1))return 53;
            }
            foreach(string spec in new[]{"泡袋13812345678","茶叶138-1234-5678","礼盒123456789012345678","礼盒\n收件信息","茶叶地址","茶叶微信"}){
                if(PurchaseFormat.WorkReminder(checklist.Replace("坑涧肉桂-SJ00900;100个;55MM×150MM",spec),1))return 54;
            }
            using(var desk=new PurchaseDesk()){
                if(desk.online||desk.save.Enabled||desk.pause.Enabled||desk.replay.Enabled||desk.items.CheckedItems.Count!=2||
                    !desk.preview.Text.Contains("颜色：黄色")||!desk.preview.Text.Contains("颜色：红色"))return 11;
                desk.Opacity=0;desk.ShowInTaskbar=false;desk.Show();desk.tick.Stop();Application.DoEvents();
                if(!desk.preview.Text.Contains("颜色：黄色")||desk.preview.Bottom>=desk.simulate.Top)return 24;
                if(capture){
                    foreach(int i in new[]{0,1,4,5,6,7,8,9}){
                        desk.tabs.SelectedIndex=i;
                        Application.DoEvents();
                        using(var b=new Bitmap(desk.Width,desk.Height)){
                            desk.DrawToBitmap(b,new Rectangle(Point.Empty,desk.Size));
                            b.Save(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"purchase-"+i+".png"));
                        }
                    }
                }
                if(!desk.proof.Text.Equals("商品：刻度半斤\r\n颜色：红色\r\n进货：3件\r\n备注：送至百鑫"))return 25;
                if(desk.manualTest.Enabled||desk.manualStop.Enabled||desk.again.Enabled||desk.handled.Enabled||
                   desk.verifySent.Enabled||desk.verifyUnsent.Enabled||desk.manualInfo.Bottom>=desk.manualStop.Top||
                   desk.caseInfo.Bottom>=desk.fix.Top)return 26;
                if(PD.Destination(new Row{{"room",4},{"kind","异常提醒"}})!="北极星通知中心")return 27;
                desk.tabs.SelectedIndex=0;
                var device=new Row{{"version","0.25.1"},{"at",100}};
                var live=desk.data;live["device"]=device;live["now"]=121;
                live["base"]=2;
                var job=new Row{{"receipt_id",123},{"vendor",7},{"room",2},{"text","进货测试2204单SJ1098岩味半斤黄色20套共1件送百鑫请勿备货"}};
                var proposal=new Row{{"token","offline"},{"parts",new[]{job}}};
                var ids=new[]{123};
                if(PD.CheckPlan(proposal,desk.Rule,7,ids)!=job.S("text")||!PD.Online(live))return 12;
                string notice="商品：岩味半斤\n颜色：黄色\n进货：1件\n备注：送至百鑫（测试2204，请勿备货）";
                var pair="商品：茶礼半斤\n颜色：红色、黄色\n进货：红色1件、黄色1件\n备注：送至百鑫（测试2201，请勿备货）";
                var actual=pair.Replace("（测试2201，请勿备货）","");
                if(!PurchaseFormat.ForRoom(actual,5)||PurchaseFormat.ForRoom(actual,2)||
                   PurchaseFormat.ForRoom(actual,4)||PurchaseFormat.ForRoom(pair,5)||
                   PurchaseFormat.ForRoom(actual+"\n附言",5)||PurchaseFormat.ForRoom(actual+"（单号2201）",5)||
                   !PurchaseFormat.ForRoom("商品：刻度半斤\n颜色：红色\n进货：3件\n备注：送至百鑫",5)||
                   PurchaseFormat.ForRoom("商品：刻度半斤\n颜色：红色\n进货：3件\n备注：送至百鑫（单号2201）",5))return 51;
                if(!PurchaseFormat.Valid(pair)||PurchaseFormat.Internal(pair)||PurchaseFormat.Valid(pair.Replace("黄色1件","蓝色1件"))||
                    PurchaseFormat.Valid(pair.Replace("、黄色1件",""))||PurchaseFormat.Valid(pair.Replace("请勿备货","请备货"))||
                    !PurchaseFormat.Internal("进货通知已发送\n厂家：鑫创艺，送至百鑫\n商品：茶礼半斤红色1件、黄色1件\n测试2202原单2201 20:04"))return 41;
                job["text"]=notice;
                if(PD.CheckPlan(proposal,desk.Rule,7,ids)!=notice.Replace("\n","\r\n"))return 26;
                foreach(string bad in new[]{notice.Replace("请勿备货",""),notice.Replace("\n",""),notice+"\n另发",notice.Replace("进货：","件数：")}){
                    if(PurchaseFormat.Valid(bad))return 27;
                }
                foreach(int room in new[]{0,1,3,4}){
                    job["room"]=room;
                    try{PD.CheckPlan(proposal,desk.Rule,7,ids);return 13;}catch(InvalidDataException){}
                }
                job["room"]=2;
                try{PD.CheckPlan(proposal,desk.Rule,8,ids);return 14;}catch(InvalidDataException){}
                try{PD.CheckPlan(proposal,desk.Rule,7,new[]{124});return 15;}catch(InvalidDataException){}
                job["text"]="取消测试";
                try{PD.CheckPlan(proposal,desk.Rule,7,ids);return 16;}catch(InvalidDataException){}
                desk.online=true;desk.plan=proposal;desk.Gates();
                if(desk.replay.Enabled)return 17;
                live["paused"]=false;live["now"]=122;desk.Gates();
                if(desk.replay.Enabled)return 18;
                live["now"]=121;desk.Gates();
                if(!desk.replay.Enabled)return 19;
                desk.groups.SelectedIndex=0;desk.Gates();
                if(desk.replay.Enabled||desk.save.Enabled||!desk.dirty)return 20;
                desk.ShowReport(new Row{{"rows",new[]{new Row{{"state","confirmed"},{"mark","正确"}},new Row{{"state","skipped"},{"mark","未核对"}}}}});
                if(!desk.metrics.Text.Contains("100")||desk.report.Items.Count!=2)return 21;
                desk.Offline();
                if(desk.report.Items.Count!=0||desk.save.Enabled||desk.replay.Enabled||desk.api!=null)return 22;
            }
            return 0;
        }catch(Exception ex){Console.Error.WriteLine(ex);return 23;}
    }
}