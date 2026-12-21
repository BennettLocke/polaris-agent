"""Read B's active worker receipt without credentials, messages or changes."""

import sys
from pathlib import Path

SCRIPT = """
import os,json,time,hashlib
from pathlib import Path
lab=Path(os.environ['PROGRAMDATA'])/'Polaris-B/Lab19'
p=lab/'run'
def read(n):
    return json.loads((p/(n+'.json')).read_text('utf-8-sig'))
v=read('knowledge21')
digest=hashlib.sha256((p/'knowledge211-cache.json').read_bytes()).hexdigest()
age=int(time.time())-v['at']
ok=(0<=age<35 and v['worker']=='0.21.1' and digest==v['version'] and read('health')['phase']=='running')
print(json.dumps(dict(worker=v['worker'],hash=digest[:12],count=v['count'],seconds=age,verified=ok)))
if not ok:raise SystemExit(1)
"""


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "local/deployment"))
    import station_a

    print(station_a.ssh("python -B -", SCRIPT.encode(), timeout=15))


if __name__ == "__main__":
    main()
