"""Install a versioned test slot. Never start or arm the desktop from SSH."""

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
lab=desk/slot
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
mod=lab/'versions'/id
modules=[k for k in manifest if k.endswith('.py')]
def same():
    return all(digest(mod/k)==manifest[k] for k in modules)
if op=='install':
    if h.get('armed') or (lab/'run/armed').exists():raise ValueError('already armed')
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
    mod.mkdir(exist_ok=True)
    for k in modules:
        if not (mod/k).exists():put(mod/k,checked(k))
    if not same():raise ValueError('module revision')
    self_test(core)
    if op=='install':
        manager=lab/manager_name
        orig={p:p.read_bytes() if p.exists() else None for p in (manager,ctl/'active.txt',ctl/'candidate.txt')}
        try:
            protect(manager,checked(manager_name))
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
    checks=[read(lab/'results'/(n+'.json')) for n in ('regress','erp')]
    if not any(r.get('revision')==id and r.get('ok') and r.get('sendCount')==0 for r in checks):
        raise ValueError('missing regression for this revision')
    p=read(lab/'run/progress.json')
    if (not h.get('armed') or h['testing'] or h['requested'] or h['phase']!='running' or
        h['worker']!=p.get('pid') or p.get('pending') or not p.get('dry') or not same() or h['version']!=id or digest(core)!=id
        or (ctl/'candidate.txt').read_text()!=id or
        time.time()-(lab/'run/health.json').stat().st_mtime>10):
        raise ValueError('not yet verified')
    protect(ctl/'active.txt',id.encode('ascii'))
    if 'Notice22.exe' in manifest and digest(lab/'Notice22.exe')!=manifest['Notice22.exe']:
        protect(lab/'Notice22.exe',checked('Notice22.exe'))
    if 'Notice22.exe' in manifest:self_test(lab/'Notice22.exe')
if op in ('verify','promote') and 'Notice22.exe' in manifest and digest(lab/'Notice22.exe')!=manifest['Notice22.exe']:
    raise ValueError('purchase supervisor mismatch')
test=None
if op in ('regress','erp'):
    if not same() or digest(core)!=id:
        raise ValueError('regression version')
    if any(digest(desk/'AutoIM/Reader15'/n)!=s for n,s in dependencies.items()):
        raise ValueError('reader revision')
    result=sp.run([str(desk/'AutoIM/runtime/python.exe'),'-I','-B','-X','utf8',str(mod/scenario)]+(['--erp'] if op=='erp' else []),
        cwd=desk/'AutoIM/Reader15',timeout=310 if scenario=="scenario22.py" else 180,capture_output=True,creationflags=sp.CREATE_NO_WINDOW|sp.BELOW_NORMAL_PRIORITY_CLASS)
    if result.returncode:
        if scenario=='scenario22.py':raise RuntimeError('notice regression: '+result.stderr.decode('utf8','replace')[-260:])
        raise RuntimeError('regression failed, exit '+str(result.returncode)+' '+str([line for line in result.stderr.decode('utf8','replace').splitlines() if 'File ' in line][-3:]))
    test=json.loads(result.stdout.decode('utf8').strip().splitlines()[-1])
    if test.get('ok')!=True:raise ValueError('regression')
    test.update(at=time.time(),runner=manifest[scenario],revision=id)
    put(lab/'results'/(op+'.json'),json.dumps(test).encode('ascii'))
print(json.dumps(dict(regression=test,scenarios=same(),manager=digest(lab/manager_name)==manifest[manager_name],core=digest(core)==id,
    active=digest(ctl/'active.txt')==hashlib.sha256(id.encode()).hexdigest(),
    staged=digest(ctl/'candidate.txt')==hashlib.sha256(id.encode()).hexdigest(),
    incompatible=[n for n,s in dependencies.items() if digest(desk/'AutoIM/Reader15'/n)!=s],
    reader=(desk/'AutoIM/runtime/python.exe').exists())))
"""


def main(op, *, auto=False, knowledge=False, purchase=False):
    if op not in ("verify", "install", "stage", "promote", "regress", "erp"):
        raise ValueError("operation")
    if knowledge and (not auto or op=="install"):
        raise ValueError("knowledge requires the running Lab19 supervisor")
    slot = "Lab19" if auto else "Lab18"
    scenario = "scenario19.py" if auto else "scenario18.py"
    if knowledge:
        scenario = "scenario21.py"
    manager_name = slot + ".exe"
    if purchase:
        scenario = "scenario22.py"
    src = ROOT / "build" / slot
    if auto and (src / "knowledge.txt").exists()!=knowledge:
        raise ValueError("rebuild worker for the selected version first")
    files = {k: (src / k).read_bytes() for k in (manager_name, "Core.exe")}
    names = ["flow18.py", "scenario18.py", "reader17.py", "inspect02.py"]
    if auto:
        sys.path.insert(0, str(ROOT / "desktop/lab19"))
        from policy_source import policy

        files["policy19.py"] = policy()
        if (src / "Core/policy19.py").read_bytes() != files["policy19.py"]:
            raise ValueError("policy changed")
        names.extend(["flow19.py", "scenario19.py"])
    if knowledge:
        names.extend(["flow21.py", "scenario21.py", "knowledge21.py", "cloud21.py"])
    if purchase:
        names.extend(["contract22.py","flow22.py","scenario22.py","scanner25.py"])
        files["Notice22.exe"] = (src / "Notice22.exe").read_bytes()
    for name in names:
        files[name] = (src / "Core" / name).read_bytes()
        base = {"reader17.py": "lab17", "inspect02.py": "sendtest"}.get(
            name, "lab19" if name.endswith("19.py") else "lab18"
        )
        if name.endswith("21.py"):
            base = "lab21"
        if name.endswith("22.py") or name=="scanner25.py":
            base = "lab22"
        if files[name] != (ROOT / "desktop" / base / name).read_bytes():
            raise ValueError("rebuild first: " + name)
    manifest = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if (src / "active.txt").read_text().strip() != manifest["Core.exe"]:
        raise ValueError("rebuild first")
    payload = {
        k: base64.b64encode(v).decode()
        for k, v in files.items()
        if op == "install" or (op == "stage" and k != manager_name) or (op=="promote" and k=="Notice22.exe")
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
        f"slot={slot!r};scenario={scenario!r};manager_name={manager_name!r}\n"
        f"op={op!r};manifest={manifest!r};payload={payload!r};dependencies={dependencies!r}\n"
        + REMOTE
    )
    result = json.loads(
        station_a.ssh("python -B -", src.encode(), timeout=340 if op in ("regress", "erp") else 60)
    )
    print(result)
    return int(
        bool(result["incompatible"])
        or not all(
            result[x]
            for x in (
                ("core", "staged", "manager", "reader", "scenarios")
                if op in ("stage", "regress", "erp")
                else ("core", "manager", "reader", "active", "staged", "scenarios")
            )
        )
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "verify"))
