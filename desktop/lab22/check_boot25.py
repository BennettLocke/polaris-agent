"""Run the packaged reader entry point with temporary state, no real relay or desktop."""
from pathlib import Path
import os
import subprocess as sp,tempfile
root=Path(__file__).resolve().parents[2]/"build"
lab=root/"Lab19"
cwd=root/"AutoIM/Reader15"
py=lab.parent/'AutoIM/runtime/python.exe'
with tempfile.TemporaryDirectory() as tmp:
 env=dict(os.environ,PROGRAMDATA=tmp,LOCALAPPDATA=tmp)
 (Path(tmp)/'Polaris-B/Lab19/run').mkdir(parents=True)
 command="""from pathlib import Path
import sys,os,runpy
sys.path.insert(0,os.getcwd())
import subprocess
orig=subprocess.Popen
class NoWire:
 def __init__(self,*args,**kw):
    self.proc=orig([sys.executable,'-I','-B','-c','import sys;[(print("{}",flush=True)) for line in sys.stdin]'],**kw)
 def __getattr__(self,k):return getattr(self.proc,k)
subprocess.Popen=NoWire
runpy.run_path(sys.argv[1],run_name='__main__')
"""
 # Use a test double at the pipe endpoints, keep real process creation and the OCR audit hook.
 cmd=[str(py),'-I','-B','-X','utf8','-c',command,str(lab/'Core'/'flow22.py')]
 res=sp.run(cmd,input=b'',cwd=cwd,capture_output=True,creationflags=sp.CREATE_NO_WINDOW,env=env,timeout=40)
 if res.returncode:
    raise SystemExit(res.stderr.decode("utf8","replace")[-1000:] or "worker boot failed")
 print("B boot test passed with isolated pipe peers")
