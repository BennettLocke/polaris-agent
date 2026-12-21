"""Reproducible B installation. Default operation is read-only verification."""

import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local/deployment"))
import station_a

REMOTE = r"""
import os,base64,json,hashlib,socket,subprocess as sp,uuid
from pathlib import Path
if socket.gethostname().upper()!='HVV' or os.environ['USERNAME'].lower()!='polarisops':
    raise ValueError('Unexpected machine')
desk=Path(os.environ['PROGRAMDATA'])/'Polaris-B'
lab=desk/'Lab16'
if not (desk/'AutoIM/runtime/python.exe').is_file() or not (desk/'AutoIM/Reader15/summary.json').exists():
    raise RuntimeError('Reader15 required')
def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None
def safe(name):
    p=(desk/name).resolve()
    if not p.is_relative_to(desk.resolve()):raise ValueError('path')
    return p
if install:
    h=lab/'run/health.json'
    if (lab/'run/armed').exists() or (h.exists() and json.loads(h.read_text('utf-8-sig'))['armed']):
        raise RuntimeError('In use. Stage a worker in the debug center instead.')
    out=sp.check_output(['tasklist.exe','/FO','CSV','/FI','IMAGENAME eq Lab16.exe'])
    if b'lab16.exe' in out.lower():raise RuntimeError('Close Lab16 first')
    if json.loads((desk/'AutoIM/Reader15/summary.json').read_text('utf-8-sig')).get('state')=='running':
        raise RuntimeError('Reader15 is active')
    for name in ['versions','control','results','run']:
        p=safe('Lab16/'+name)
        p.mkdir(exist_ok=True,parents=True)
        if name in ('results','run'):
            sp.run(['icacls.exe',str(p),'/grant:r',r'HVV\94558:(OI)(CI)(M)'],check=True,capture_output=True)
    def write(p,data):
        tmp=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
        with tmp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(p)
    restore=[]
    try:
        for name,sha in manifest.items():
            p=safe(name)
            old=digest(p)
            if sha==old:continue
            new=base64.b64decode(payload[name],validate=True)
            if hashlib.sha256(new).hexdigest()!=sha:raise ValueError('payload')
            backup=None
            if old:
                backup=safe('Lab16/versions/'+p.name+'-'+old+'.bak')
                if not backup.exists():write(backup,p.read_bytes())
                if digest(backup)!=old:raise ValueError('backup')
            write(p,new)
            restore.append((p,backup))
            if digest(p)!=sha:raise ValueError('write')
        for exe in [lab/'versions'/(worker+'.exe'),lab/'Lab16.exe']:
            sp.run([str(exe),'--self-test'],check=True,timeout=20,capture_output=True)
    except BaseException:
        for p,backup in reversed(restore):
            if backup:write(p,backup.read_bytes())
            else:p.unlink()
        raise
print(json.dumps({name:digest(safe(name))==sha for name,sha in manifest.items()}))
"""


def main(install=False):
    build = ROOT / "build/Lab16"
    worker = (build / "active.txt").read_text("ascii").strip()
    if worker != hashlib.sha256((build / "Core.exe").read_bytes()).hexdigest():
        raise ValueError("Rebuild Core.exe")
    files = {
        "Lab16/versions/" + worker + ".exe": build / "Core.exe",
        **{
            "Lab16/" + name: ROOT / "desktop/lab16" / name
            for name in ["bench.py", "soak.py", "faults.py"]
        },
        "AutoIM/Reader15/watch.py": ROOT / "desktop/autoim/watch/watch.py",
        "AutoIM/Reader15/advice.py": ROOT / "desktop/autoim/station/advice.py",
        "Lab16/Lab16.exe": build / "Lab16.exe",
        "Lab16/control/candidate.txt": build / "active.txt",
        "Lab16/control/active.txt": build / "active.txt",
    }
    manifest = {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in files.items()}
    payload = (
        {k: base64.b64encode(v.read_bytes()).decode() for k, v in files.items()} if install else {}
    )
    job = (
        f"install={install!r};manifest={manifest!r};payload={payload!r};worker={worker!r}\n"
        + REMOTE
    )
    checked = json.loads(station_a.ssh("python -B -", job.encode(), timeout=70))
    for name in files:
        print("OK" if checked.get(name) else "DIFF", name)
    return int(not all(checked.get(k) for k in files))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--install"]):
        raise SystemExit("Use no arguments to inspect or --install when B is stopped")
    raise SystemExit(main(bool(sys.argv[1:])))
