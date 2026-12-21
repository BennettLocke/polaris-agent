"""Only deploy the dedicated v17 slot. Never start or arm the desktop from SSH."""

import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local/deployment"))
import station_a

REMOTE = r"""
import os,base64,json,hashlib,socket,subprocess as sp,uuid,time
from pathlib import Path
if socket.gethostname().upper()!='HVV' or os.environ['USERNAME'].lower()!='polarisops':
    raise ValueError('wrong host')
desk=Path(os.environ['PROGRAMDATA'])/'Polaris-B'
lab=desk/'Lab17'
ctl=lab/'control'
def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None
def read(p):
    return json.loads(p.read_text('utf-8-sig')) if p.exists() else {}
def put(p,b):
    if not p.resolve().is_relative_to(lab.resolve()):raise ValueError('path')
    tmp=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    with tmp.open('xb') as w:
        w.write(b);w.flush();os.fsync(w.fileno())
    tmp.replace(p)
def checked(k):
    data=base64.b64decode(payload[k],validate=True)
    if hashlib.sha256(data).hexdigest()!=manifest[k]:raise ValueError('transfer')
    return data
def protect(p,data):
    if p.exists() and p.read_bytes()!=data:
        backup=lab/'versions'/(p.name+'.'+digest(p)+'.bak')
        if not backup.exists():put(backup,p.read_bytes())
        if digest(backup)!=digest(p):raise IOError('backup')
    put(p,data)
def self_test(p):
    sp.run([str(p),'--self-test'],timeout=18,check=True,capture_output=True)
id=manifest['Core.exe']
core=lab/'versions'/(id+'.exe')
h=read(lab/'run/health.json')
old=read(desk/'Lab16/results/stage-0.json')
if op=='install':
    if h.get('armed') or (lab/'run/armed').exists():raise ValueError('already armed')
    if not (old.get('state')=='passed' and old.get('active',0)>=1800 and old.get('errors')==0
            and old.get('interruptions')==0 and old.get('readings',0)>100):
        raise ValueError('wait for 30 min acceptance')
    for folder in ['versions','control','run','results']:
        p=lab/folder
        p.mkdir(exist_ok=True,parents=True)
        if folder in ('run','results'):
            sp.run(['icacls.exe',str(p),'/grant:r',r'HVV\94558:(OI)(CI)(M)'],check=True,capture_output=True)
if op in ('install','stage'):
    for name,sha in dependencies.items():
        if digest(desk/'AutoIM/Reader15'/name)!=sha:raise ValueError('reader revision '+name)
    if not core.exists():put(core,checked('Core.exe'))
    if digest(core)!=id:raise ValueError('worker slot')
    self_test(core)
    if op=='install':
        manager=lab/'Lab17.exe'
        orig={p:p.read_bytes() if p.exists() else None for p in (manager,ctl/'active.txt',ctl/'candidate.txt',lab/'scenarios.py')}
        try:
            protect(manager,checked('Lab17.exe'))
            protect(lab/'scenarios.py',checked('scenarios.py'))
            protect(ctl/'active.txt',id.encode('ascii'))
            protect(ctl/'candidate.txt',id.encode('ascii'))
            self_test(manager)
        except BaseException:
            for p,data in orig.items():
                if data is not None:put(p,data)
                elif p.is_file():p.unlink()
            raise
    else:protect(ctl/'candidate.txt',id.encode('ascii'))
if op=='promote':
    p=read(lab/'run/progress.json')
    if (not h.get('armed') or h['testing'] or h['requested'] or h['phase']!='running' or
        h['worker']!=p.get('pid') or p['pending'] or h['version']!=id or digest(core)!=id
        or (ctl/'candidate.txt').read_text()!=id or
        time.time()-(lab/'run/health.json').stat().st_mtime>10):
        raise ValueError('not yet verified')
    protect(ctl/'active.txt',id.encode('ascii'))
test=None
if op=='regress':
    if digest(lab/'scenarios.py')!=manifest['scenarios.py'] or digest(core)!=id:
        raise ValueError('regression version')
    if any(digest(desk/'AutoIM/Reader15'/n)!=s for n,s in dependencies.items()):
        raise ValueError('reader revision')
    result=sp.run([str(desk/'AutoIM/runtime/python.exe'),'-I','-B','-X','utf8',str(lab/'scenarios.py')],
        cwd=desk/'AutoIM/Reader15',timeout=120,capture_output=True,creationflags=sp.CREATE_NO_WINDOW|sp.BELOW_NORMAL_PRIORITY_CLASS)
    if result.returncode:
        raise RuntimeError('regression failed, exit '+str(result.returncode))
    test=json.loads(result.stdout.decode('utf8').strip().splitlines()[-1])
    if test.get('ok')!=True:raise ValueError('regression')
    test.update(at=time.time(),runner=manifest['scenarios.py'],revision=id)
    put(lab/'results/scenarios.json',json.dumps(test).encode('ascii'))
print(json.dumps(dict(regression=test,scenarios=digest(lab/'scenarios.py')==manifest['scenarios.py'],manager=digest(lab/'Lab17.exe')==manifest['Lab17.exe'],core=digest(core)==id,
    active=digest(ctl/'active.txt')==hashlib.sha256(id.encode()).hexdigest(),
    staged=digest(ctl/'candidate.txt')==hashlib.sha256(id.encode()).hexdigest(),
    incompatible=[n for n,s in dependencies.items() if digest(desk/'AutoIM/Reader15'/n)!=s],
    stage0=old.get('state'),reader=(desk/'AutoIM/runtime/python.exe').exists())))
"""


def main(op):
    if op not in ("verify", "install", "stage", "promote", "regress"):
        raise ValueError("operation")
    src = ROOT / "build/Lab17"
    files = {k: (src / k).read_bytes() for k in ("Lab17.exe", "Core.exe")}
    files["scenarios.py"] = Path(__file__).with_name("scenarios.py").read_bytes()
    manifest = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if (src / "active.txt").read_text().strip() != manifest["Core.exe"]:
        raise ValueError("rebuild first")
    payload = {
        k: base64.b64encode(v).decode()
        for k, v in files.items()
        if op == "install" or (op == "stage" and k == "Core.exe")
    }
    dependencies = {
        n + ".py": hashlib.sha256(
            (ROOT / "build/AutoIM/Reader15" / (n + ".py")).read_bytes()
        ).hexdigest()
        for n in (
            "integrated",
            "adaptive",
            "groups",
            "advice",
            "watch",
            "rehearsal",
            "senders",
            "continuity",
            "preview_link",
            "https_preview",
        )
    }
    src = (
        f"op={op!r};manifest={manifest!r};payload={payload!r};dependencies={dependencies!r}\n"
        + REMOTE
    )
    result = json.loads(
        station_a.ssh("python -B -", src.encode(), timeout=145 if op == "regress" else 60)
    )
    print(result)
    return int(
        bool(result["incompatible"])
        or not all(
            result[x]
            for x in (
                ("core", "staged")
                if op == "stage"
                else ("core", "manager", "reader", "active", "staged", "scenarios")
            )
        )
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "verify"))
