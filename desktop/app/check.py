"""Full local release and supervisor exercise. No live API, client, keys or registry."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from threading import Thread

from build import build, HERE
from publish import upload,git
from https_release import inventory


def main():
    with tempfile.TemporaryDirectory(prefix="polaris-qa-") as folder:
        root = Path(folder)
        pub = root/"public.xml"
        vault = root/"qa.dpapi"
        cli = ["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(HERE/"sign.ps1")]
        opts = ["-PublicKeyPath",str(pub),"-Vault",str(vault)]
        subprocess.run(cli+["init"]+opts,check=True)
        rev = "d"*40
        entry = build("preview",root/"base",rev,"0.29.0",key=pub,qa=True)
        new = build("preview",root/"candidate",rev,"0.29.1",pub,True)
        subprocess.run(cli+["sign"]+opts+["-Channel","preview","-Exe",str(new),
                       "-Output",str(root/"dist"),"-Commit",rev],check=True)
        source = root/"dist/preview"
        package = json.loads((source/"latest.json").read_text("utf8"))
        sha = package["sha"]
        files = inventory(source, "preview", rev)
        assert [f.name for f in files] == [sha+".exe", "latest.json"]
        assert (source/"SHA256SUMS").read_text("ascii").startswith(sha+"  ")
        data = root/"preview"
        data.mkdir()
        bare=root/"qa.git"
        subprocess.run(["git","init","--bare","--quiet",str(bare)],check=True)
        manifest=source/"latest.json"
        manifest.write_text(json.dumps(dict(package,version="0.29.0")),encoding="utf8")
        upload(str(bare),root/"dist","preview",rev)
        manifest.write_text(json.dumps(package),encoding="utf8")
        upload(str(bare),root/"dist","preview",rev)
        assert not git(bare,"branch","--list","master")
        try:
            upload(str(bare),root/"dist","stable","0"*40)
        except ValueError:
            pass
        else:
            raise AssertionError("Unmatched preview accepted")
        try:
            upload(str(bare),root/"dist","preview",rev)
        except ValueError:
            pass
        else:
            raise AssertionError("Duplicate version accepted")
        env = dict(os.environ, POLARIS_QA_PATH=folder, POLARIS_QA_GIT=str(bare),
                   POLARIS_QA_GIT_EXE=shutil.which("git"))
        def run(*args):
            return subprocess.run([str(entry),*args],env=env,timeout=85,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode
        stable = build("stable",root/"candidate",rev,"0.29.1",pub,True)
        rc=subprocess.run([str(stable),"--service-check"],env=env,timeout=50,
                          creationflags=subprocess.CREATE_NO_WINDOW).returncode
        print((root/"stable/service-report").read_text(),flush=True)
        assert rc==0
        # The watchdog itself becomes the hidden supervisor. A second tick must
        # neither launch a desktop nor signal the existing UI to open.
        qa = root/"stable"
        (qa/"scenario").write_text("hold")
        (qa/"watchdog-attempts").unlink()
        def launch(*args):
            return subprocess.Popen([str(stable),*args],env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        with launch("--watchdog") as host:
            for _ in range(100):
                if (qa/"holding").exists():break
                time.sleep(.1)
            assert (qa/"holding").exists()
            assert launch("--watchdog").wait(10)==0 and host.poll() is None
            assert launch().wait(10)==0 and host.wait(10)==0
        assert (qa/"launches").read_text().splitlines()==["0.29.1"]
        print("watchdog silent duplicate OK",flush=True)
        subprocess.run(cli+["sign"]+opts+["-Channel","stable","-Exe",str(stable),
                       "-Output",str(root/"dist"),"-Commit",rev],check=True)
        upload(str(bare),root/"dist","stable",rev)
        with ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(root/"dist"))) as server:
            env["POLARIS_QA_URL"]="http://127.0.0.1:"+str(server.server_port)
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                rc=run("--verify")
                report=(data/"report").read_text()
                print(report,flush=True)
                assert rc==0
            finally:
                server.shutdown()
        shutil.copyfile(source/"latest.json",data/(sha+".json"))
        shutil.copyfile(new,data/(sha+".exe"))
        launches=data/"launches"
        pointer=data/"versions.json"
        old,up="0.29.0","0.29.1"
        (data/"scenario").write_text("tray")
        rc=run()
        assert rc==0,(rc,(data/"events.log").read_text() if (data/"events.log").exists() else "")
        recall_ms = int((data/"tray-ok").read_text())
        print("tray OK, WM_HOTKEY recall", recall_ms, "ms", flush=True)
        assert recall_ms < 100
        for scenario,expected in (("success",[up]),("manual",[up,old]),
                                  ("bad-start",[up,old]),("crash",[up,up,up,old])):
            (data/"scenario").write_text(scenario)
            launches.write_text("")
            pointer.write_text(json.dumps(dict(current="base",previous="",highest=old,trial=sha)))
            assert run()==0, scenario
            assert launches.read_text().splitlines()==expected,(scenario,launches.read_text())
            assert json.loads(pointer.read_text())["current"]==(sha if scenario=="success" else "base")
            print(scenario, "OK", flush=True)


if __name__=="__main__":
    main()
