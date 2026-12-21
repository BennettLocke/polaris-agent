"""Local Windows build gate. The only optional remote write here is master."""
import os
import subprocess
import sys

from build import ROOT
from publish import ORIGIN, git


def check(*args, python=sys.executable):
    subprocess.run([python, "-B", *args], cwd=ROOT, check=True, env=dict(os.environ,PYTHONUTF8="1"))


def verify():
    env = ROOT/".venv"/"Scripts"/"python.exe"
    check("-m","pytest","-q","-o","addopts=",python=str(env) if env.exists() else sys.executable)
    check("-m","unittest","discover","-s","website","-p","test*.py")
    check("desktop/lab22/check_client.py")
    check("desktop/lab22/check_auto251.py")
    check("desktop/app/build.py")
    check("desktop/app/check.py")


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--push-source"]):
        raise SystemExit("Usage: python -B desktop/app/verify.py [--push-source]")
    rev=git(ROOT,"rev-parse","HEAD").decode()
    if "--push-source" in sys.argv and git(ROOT,"status","--porcelain"):
        raise SystemExit("Commit or set aside unfinished work first")
    verify()
    if "--push-source" in sys.argv:
        if git(ROOT,"status","--porcelain") or git(ROOT,"rev-parse","HEAD").decode()!=rev:
            raise SystemExit("Source changed during tests")
        git(ROOT,"push",ORIGIN,rev+":refs/heads/master")
        if git(ROOT,"ls-remote",ORIGIN,"refs/heads/master").split()[0].decode()!=rev:
            raise SystemExit("Remote revision changed")
        print("Verified Gitee master",rev)
