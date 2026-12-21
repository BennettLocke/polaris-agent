"""No connection, desktop startup, or queue operation in the update checks."""

import pytest

from desktop.diagnostics.resume22 import finish


def snapshot(version="new", **kw):
    return {
        "age": 2,
        "health": {**dict(armed=True, phase="running", version=version, worker=12), **kw},
        "progress": {"pid":12, "dry":4},
        "notices":{"version":"0.25.1"},
        "scenarios":{"revision":"new","ok":True,"sendCount":0}
    }


def test_guarded_resume():
    sequence=iter([snapshot("prior"),snapshot("prior"),snapshot(testing=True),snapshot()])
    actions=[]
    def call(op,full):
        actions.append(op)
        if op=="status":
            return next(sequence)
    def check(op):
        actions.append(op)
        return {"active":"promote" in actions}
    assert "重启" in finish(call, "new",check,lambda _:None)
    assert actions==["verify","status","reload","status","status","status","promote","verify"]


@pytest.mark.parametrize("case",["stale","closed","held","pending","wrong","test","untested","fault","count","old"])
def test_no_promotion(case):
    state=snapshot()
    if case=="stale":
        state["age"]=55
    if case=="closed":
        state["health"]["armed"]=False
    if case=="held":
        state["health"]["phase"]="blocked"
    if case=="pending":
        state["progress"]["pending"]=True
    if case=="wrong":
        state["scenarios"]["revision"]="prior"
    if case=="test":
        state["health"]["testing"]=True
    if case=="untested":
        state["progress"]["dry"]=0
    if case=="fault":
        state["scenarios"]["ok"]=False
    if case=="count":
        state["scenarios"]["sendCount"]=1
    if case=="old":
        state["notices"]["version"]="0.22.1"
    seen=[]
    def check(op):
        seen.append(op)
        return {"active":False}
    with pytest.raises(RuntimeError):
        finish(lambda op,full:state,"new",check,lambda _:None,attempts=2)
    assert seen==["verify"]

def test_new_module_stages_before_reloading():
    seen=[]
    def run(op):
        seen.append(op)
        return dict(active="promote" in seen,core="regress" in seen,staged="regress" in seen,scenarios="regress" in seen)
    def call(op,full):
        seen.append(op)
        if op=="status":
            return snapshot("new" if "reload" in seen else "prior")
    finish(call,"new",run,lambda _:None,attempts=2)
    assert seen==["verify","status","stage","regress","verify","status","reload","status","promote","verify"]
