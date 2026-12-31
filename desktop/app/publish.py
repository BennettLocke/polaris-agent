"""Explicit release workflow. Pushing master never publishes a desktop update."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from build import build, ROOT, HERE

ORIGIN = "https://gitee.com/b945582097/polaris-client.git"
REF = "refs/heads/desktop-releases"


def git(root, *args, data=None):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], input=data,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
    ).strip()


def upload(origin, folder, channel, commit):
    """Use a disposable bare index. Keep both channels, no force push or checkout."""
    with tempfile.TemporaryDirectory(prefix="polaris-feed-") as t:
        git(t,"init","--bare","--quiet")
        branch = git(t,"ls-remote",origin,REF)
        parents = []
        if branch:
            git(t,"fetch","--quiet","--no-tags",origin,REF)
            old=git(t,"rev-parse","FETCH_HEAD").decode()
            parents=["-p",old]
            git(t,"read-tree",old)
        def previous(name):
            if not parents:
                return {}
            spec=f"{parents[-1]}:{name}/latest.json"
            return json.loads(git(t,"show",spec)) if parents and git(t,"ls-tree",parents[-1],name+"/latest.json") else {}
        if channel=="stable" and previous("preview").get("commit")!=commit:
            raise ValueError("Publish and test a preview of this exact commit first")
        manifest=folder/channel/"latest.json"
        package=json.loads(manifest.read_text("utf8"))
        binary=manifest.with_name(package["sha"]+".exe")
        if (package["commit"]!=commit or package["channel"]!=channel
                or hashlib.sha256(binary.read_bytes()).hexdigest()!=package["sha"]):
            raise ValueError("Wrong artifact")
        existing=previous(channel)
        if existing:
            def version(d):
                return tuple(map(int,d["version"].split(".")))
            if version(existing)>=version(package):
                raise ValueError("Increment desktop version before publishing")
            git(t,"update-index","--index-info",data=f"0 {'0'*40}\t{channel}/{existing['sha']}.exe\n".encode())
        for f in (manifest,binary):
            digest=git(t,"hash-object","-w","--stdin",data=f.read_bytes()).decode()
            git(t,"update-index","--add","--cacheinfo",f"100644,{digest},{channel}/{f.name}")
        tree=git(t,"write-tree").decode()
        sha=git(t,"-c","user.name=Polaris Publisher","-c","user.email=build@polaris.local",
                "commit-tree",tree,*parents,"-m",f"{channel} {package['version']} from {commit}").decode()
        if Path(origin).is_dir():
            # check.py builds its feed in a disposable local bare repository.
            git(origin,"fetch","--quiet","--no-tags",t,sha+":"+REF)
        else:
            git(t,"push",origin,sha+":"+REF)
        if git(t,"ls-remote",origin,REF).split()[0].decode()!=sha:
            raise RuntimeError("Remote branch changed during publication")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("channel",choices=["preview","stable"])
    parser.add_argument("--publish",action="store_true",help="Push signed files to desktop-releases")
    args=parser.parse_args()
    if git(ROOT,"status","--porcelain"):
        raise ValueError("Commit source and run checks first")
    commit=git(ROOT,"rev-parse","HEAD").decode()
    if git(ROOT,"ls-remote",ORIGIN,"refs/heads/master").split()[0].decode()!=commit:
        raise ValueError("Remote master must match the local revision")
    target=ROOT/"build"/"signed"/commit
    exe=build(args.channel,target/"compile",commit)
    subprocess.run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(HERE/"sign.ps1"),
                    "sign","-Channel",args.channel,"-Exe",str(exe),"-Output",str(target),"-Commit",commit],check=True)
    if args.publish:
        upload(ORIGIN,target,args.channel,commit)
    print(target/args.channel)


if __name__=="__main__":
    main()
