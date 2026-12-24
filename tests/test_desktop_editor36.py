"""No live workstation, clipboard, network, or OCR provider."""
import ast
import datetime
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "desktop/lab22/flow22.py").read_text("utf8")


def load_unit(*names):
    # Importing scanner25 would start the offline OCR environment.
    tree = ast.parse(SOURCE)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in names]
    scope = {"flow21": NS(KnowledgeRooms=object), "actual_room": lambda j: j["room"]}
    exec(compile(tree, "flow22.py", "exec"), scope)
    return NS(**scope)


def test_retry_history():
    risk = load_unit("history_risk").history_risk
    now = datetime.datetime(2026, 8, 1, 14, 5).timestamp()
    msg = NS(direction="INBOUND", kind="TEXT", text="商品甲\n数量20", box=NS(top=100,bottom=160))
    args = [[msg], [("14:01", 80)], now-120, now, msg.text, False]
    assert risk(*args) == ""
    msg.direction = "OUTBOUND"
    assert risk(*args) == "suspected"
    msg.text = "商品甲\n数量2"
    assert risk(*args) == "history_gap"
    msg.direction = "INBOUND"
    for stamps in ([], [("14:04",80)], [("14:01",170)], [("昨天",80)]):
        args[1] = stamps
        assert risk(*args) == "history_gap"
    args[1], args[-1] = [("14:01",80)], True
    assert risk(*args) == "history_gap"


def test_switch_and_navigation_do_not_clear():
    rooms = load_unit("PurchaseRooms").PurchaseRooms
    app = object.__new__(rooms)
    task = dict(id="task",room=2)
    app.outbox = Mock(editor36=True)
    app.outbox.current.return_value = task
    for state in ("scroll", "layout", "title", "page"):
        app.read_sample = Mock(return_value=({"state":state},None))
        assert app.sample(None,2)[0]["state"] == state
    app.outbox.editor_event.assert_not_called()
    app.editor_candidate = task
    assert app.editor_gate(None,3,0)["state"] == "revoked"
    app.outbox.current.return_value = None
    assert app.editor_gate(None,2,0)["state"] == "revoked"


@pytest.mark.parametrize("op",["take","submit"])
def test_revoke_before_grant(op):
    cls=load_unit("Outbox").Outbox
    out=object.__new__(cls)
    out.editor36=True
    out.call=Mock(return_value={"ok":False})
    assert not out.grant({},op)
    out.call.assert_called_once_with("check"+op.title(),{})
    assert out.next is None


@pytest.mark.skipif(os.name!="nt",reason="Windows C# compiler required")
def test_editor_proof(tmp_path):
    code=(ROOT/"desktop/lab22/EditorGuard.cs").read_text("utf8")
    proof=code[code.index("static class EditorProof"):code.index("sealed partial class Observer")]
    source=tmp_path/"Guard.cs"
    source.write_text("using System; using System.Linq; using System.Globalization;\n"+proof+r'''
class Test {
    static void Check(bool ok){if(!ok)throw new Exception();}
    public static void Main(){
        var h=new IntPtr(123);
        string white=" \r\n\t\u00A0\u2002\u3000\u2028\u2029\u200B\uFEFF";
        string editor=white;
        int changes=0;
        Func<bool> erase=()=>{editor="";changes++;return true;};
        Check(EditorProof.Stable(white,white,h,h,"a","a",4,4,false,false));
        Check(EditorProof.Clear(white,()=>editor,()=>true,erase)&&editor=="");
        foreach(var s in new[]{"","@","\uFFFC"," A","1","\u0301","\u200D","\v","\0"}){
            editor=s;
            Check(!EditorProof.Clear(s,()=>editor,()=>true,erase)&&editor==s);
        }
        editor=white;
        Check(!EditorProof.Clear(white,()=>editor,()=>false,erase));
        Check(!EditorProof.Clear(white,()=>editor+"x",()=>true,erase));
        Check(changes==1);
        Check(!EditorProof.Stable(white,white,h,h,"a","a",4,4,true,false));
        Check(!EditorProof.Stable(white,white,h,h,"a","a",4,4,false,true));
        Check(!EditorProof.Stable(white,white,h,h,"a","a",4,5,false,false));
        Check(!EditorProof.Stable(white,white,h,IntPtr.Zero,"a","a",4,4,false,false));
        Check(!EditorProof.Stable(white,white,h,h,"a","b",4,4,false,false));
        Check(!EditorProof.Stable(white," ",h,h,"a","a",4,4,false,false));
    }
}''',"utf8")
    compiler=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler,"/nologo",source],cwd=tmp_path,check=True)
    subprocess.run([tmp_path/"Guard.exe"],cwd=tmp_path,check=True)
