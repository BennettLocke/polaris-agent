"""Run the Windows purchase desk through a temporary loopback-only test site."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import subprocess

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "website"))
from test_purchase import Purchases, console, p
from flask import request, jsonify, Flask
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.serving import make_server

HARNESS=r"""
using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
sealed partial class PurchaseDesk {
    [STAThread] static int Main(){
        Application.EnableVisualStyles();
        int rc=9;
        using(var ui=new PurchaseDesk()){
            ui.Opacity=0;ui.ShowInTaskbar=false;
            ui.Shown+=async delegate {
                try{await ui.Flow();rc=0;}catch(Exception ex){Console.WriteLine(ex);}
                finally{ui.dirty=ui.centerDirty=ui.dutyDirty=ui.changed25=false;ui.Close();}
            };
            Application.Run(ui);
        }
        return rc;
    }
    async Task Flow(){
        tick.Stop();
        api=new PurchaseApi();
        try{await Query();throw new Exception("unauthorized");}catch(UnauthorizedAccessException){}
        var initial=await Task.Run(()=>api.Login("desk","test"));
        online=true;
        Install(initial,6);
        supplierName.Text="新厂家进货群";
        Gates();
        if(!bindSupplier.Enabled||unbindSupplier.Enabled)throw new Exception("binding gate");
        await SupplierChange(false);Gates();
        if(!Rule.Yes("formal")||Rule.S("pending")==""||!unbindSupplier.Enabled||simulate.Enabled||
            !supplierStatus.Text.Contains("等待 B 核实"))throw new Exception("binding");
        Install(await Query(),5);
        if(watchList.Items.Count!=5||current25!=5||!Selected25.Yes("duty")||Selected25.S("mode")!="客户群"||revision25!=1)
            throw new Exception("auto-customer");
        aliases25.Text="小吴";
        if(!save25.Enabled)throw new Exception("staff gate");
        await Write25();
        if(!Selected25.Yes("duty")||revision25!=2||aliases25.Text!="小吴")throw new Exception("staff sync");
        if(dutyStart.Text!="20:00"||dutyEnd.Text!="09:00"||dutyEnable.Checked||!d3.Checked||!dutyExamples.Text.Contains("即将上班"))throw new Exception("duty init");
        dutyEnable.Checked=true;dutyStyle.SelectedIndex=1;d2.Checked=false;dutySkip.Text="2027-01-01";
        await UpdateState();Gates();
        if(!dutySave.Enabled||d2.Checked)throw new Exception("duty dirty");
        await WriteDuty();
        if(dutyDirty||dutyRevision!=1||!dutyEnable.Checked||d2.Checked||dutyTarget.Items.Count!=2||dutySkip.Text!="2027-01-01")throw new Exception("duty sync");
        dutyEnable.Checked=false;await WriteDuty();
        await Samples();
        if(items.Items.Count!=2||groups.SelectedIndex!=1||Vendor!=5)throw new Exception("samples");
        note.Text="检查";
        await Recipe(false);Gates();
        if(!save.Enabled)throw new Exception("proof");
        await Recipe(true);
        if(Rule.S("note")!="检查"||dirty)throw new Exception("save");
        items.Items[0].Checked=true;items.Items[1].Checked=true;
        await Preview();Gates();
        if(plan==null||!replay.Enabled||!preview.Text.Contains("进货：3件"))throw new Exception("preview");
        await Query(new{op="pause",value=true});
        await UpdateState();Gates();
        if(replay.Enabled)throw new Exception("paused");
        sent.Checked=true; style.SelectedIndex=1;Gates();
        if(!saveCenter.Enabled)throw new Exception("center save");
        await WriteCenter();Gates();
        if(Center.N("openCount")!=1||cases.Items.Count!=1)throw new Exception("cases");
        var record=Center.Rows("cases").First();
        await Query(new{op="caseAction",id=record.S("id"),revision=record.N("revision"),state="已处理"});
        await UpdateState();
        if(cases.Items.Count!=0)throw new Exception("closed case");
        for(int i=0;i<4;i++){
            method.SelectedIndex=i;
            var args=ManualBody();
            var sample=CheckManual(await Query(args),Room,1,i==0);
            if(!sample.Contains(Target(Room)))throw new Exception("manual preview");
        }
        var proof=await TrialProof();
        if(!trial.Enabled||!proof.S("internal").Contains("进货通知已发送"))throw new Exception("center preview");
        if(PurchaseData.Destination(new System.Collections.Generic.Dictionary<string,object>{{"room",4},{"kind","内部通知"}})!="北极星通知中心")throw new Exception("destination");
        await Query(new{op="pause",value=false});
        var body=new{op="replay",ids=planned,token=plan.S("token")};
        if((await Query(body)).N("count")!=2)throw new Exception("queue");
        try{await Query(body);throw new Exception("duplicate");}catch(ApplicationException){}
        await LoadAll(false);
        if(jobs.Items.Count!=2||items.Items[0].Checked)throw new Exception("records");
        items.Items[0].Checked=true;
        if(items.Items[0].Checked)throw new Exception("recall");
        await Report();
        if(report.Items.Count!=2)throw new Exception("report");
        Offline();
        if(api!=null||replay.Enabled||jobs.Items.Count!=0)throw new Exception("logout");
        Console.WriteLine("OK: login, scope, read, proof, save, pause, resume, preview, queue, duplicate, records, daily, logout");
    }
}
"""


def main():
    fixture = Purchases()
    try:
        fixture.setUp()
        app = fixture.c.application

        auth=Flask("login_mock")
        @auth.post("/login")
        def login():
            assert request.json == dict(username="desk", password="test")
            resp = jsonify(data={})
            resp.set_cookie("session", "admin")
            return resp

        fixture.setup_pilot()
        p.suppliers.return_value={5:"测试厂家",6:"新厂家"}
        fixture.b()
        with p.store(fixture.path+".orders") as db:
            p.discovery.observe(db,dict(scan=dict(visible=4,dots=1,other=0,total=1,skipped=0,page=0),events=[["星光客户群","群聊",True,"有未读"]]))
        with console.purchase.store(fixture.path+'.orders') as db:
            console.purchase.center.register(db,"demo-test","未找到厂家",dict(demo=True,title="刻度半斤"),alert=False)
        with TemporaryDirectory() as out:
            server = make_server("127.0.0.1", 0, DispatcherMiddleware(app, {"/api/web-auth":auth}))
            console.ORIGIN = "http://127.0.0.1:" + str(server.server_port)
            assert console.ORIGIN.startswith("http://127.0.0.1:")
            code = Path(__file__).with_name("PurchaseApi.cs").read_text("utf8")
            assert code.count("https://ai.513sjbz.com") == 1
            code = code.replace("https://ai.513sjbz.com", console.ORIGIN)
            dest = Path(out)
            (dest / "Api.cs").write_text(code, encoding="utf8")
            (dest / "Check.cs").write_text(HARNESS, encoding="utf8")
            subprocess.run([str(Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"),
                            "/nologo","/codepage:65001","/out:Test.exe","/r:System.Windows.Forms.dll",
                            "/r:System.Web.Extensions.dll","/r:System.Drawing.dll","Check.cs","Api.cs",
                            str(Path(__file__).resolve().with_name("PurchaseFormat.cs")),str(Path(__file__).resolve().with_name("PurchaseDesk.cs"))],cwd=out,check=True)
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                subprocess.run([str(dest / "Test.exe")],cwd=out,check=True,timeout=40,
                               creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            except subprocess.CalledProcessError as ex:
                print(ex.stdout.decode("utf8","replace"))
                raise
            finally:
                server.shutdown()
                server.server_close()
            order=[]
            for i in range(4):
                if i:
                    with p.store(fixture.path + ".orders") as db:
                        p.put(db, "cool", 0)
                task = fixture.b().json["job"]
                if task["room"]==2:
                    assert task["text"].endswith("请勿备货）")
                else:
                    assert task["room"]==4 and task["event"]["type"]=="sent"
                    assert task["event"]["source"] in order
                order.append(task["ref"])
                for op in ("take", "submit", "confirmed"):
                    assert fixture.b(op, task).json["ok"]
            assert [x["state"] for x in fixture.get()["jobs"]] == ["confirmed"] * 4
            print("Two supplier and two internal receipts confirmed. Live sends: 0.")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
