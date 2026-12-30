"""Build Windows desktop channels locally. No installation, login or publication."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import struct
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "desktop/lab19"))
from policy_source import policy

VERSION = "0.37.15"
SOURCES = [
    "lab19/flow19", "lab19/scenario19", "lab18/flow18", "lab18/scenario18",
    "autoim/station/adaptive", "sendtest/inspect02", "lab17/reader17", "lab21/knowledge21", "lab21/flow21",
    "lab21/scenario21", "lab21/cloud21", "lab22/contract22", "lab22/flow22",
    "qianniu/reception", "qianniu/safety",
    "lab22/scenario22", "lab22/scanner25", "lab22/learning35",
]
COMMON = ["qianniu/HostLease","lab22/PurchaseApi","lab22/PurchaseFormat","app/OperationsDesk"] + [
    "app/WindowGuard", "app/DesktopControls", "app/Gitee", "app/Packages", "app/Host", "app/Watchdog", "app/Console", "app/Service", "app/Station29",
]
ENGINE = ["lab22/EditorGuard", "lab22/PurchasePaste", "lab22/NoticeSearch", "lab16/Lab", "lab18/Guard18",
          "sendtest/StationDesktop", "lab18/Worker", "lab19/AutoReply", "wecom/Window", "wecom/Guard"]


def write_icon(path, preview):
    # Multi-size Windows BGRA icon. A four-point north star and its orbit.
    header = bytearray(struct.pack("<HHH", 0, 1, 4))
    payload = bytearray()
    for n in (16, 32, 48, 64):
        block = bytearray(struct.pack("<IiiHHIIiiII", 40,n,n*2,1,32,0,n*n*4,0,0,0,0))
        for row in range(n):
            for col in range(n):
                x,y=(col+.5)*2/n-1,(row+.5)*2/n-1
                outside=max(abs(x)-.56,0)**2+max(abs(y)-.56,0)**2>.43**2
                star=abs(x/.66)**.55+abs(y/.81)**.55<1.03
                dot=(x-.48)**2+(y-.48)**2<.012
                rgb=(67,76,166) if preview else (0,105,103)
                if dot:
                    rgb=(255,203,104)
                if star:
                    rgb=(255,255,255)
                block.extend((*rgb[::-1],0 if outside else 255))
        block.extend(bytes(n*((n+31)//32)*4))
        header.extend(struct.pack("<BBBBHHII", n,n,0,0,1,32,len(block),70+len(payload)))
        payload.extend(block)
    path.write_bytes(header+payload)


def build(channel, out, revision, number=VERSION, key=HERE / "publisher.xml", qa=False):
    assert channel in ("stable", "preview")
    assert re.fullmatch(r"[a-f0-9]{40}", revision)
    assert re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", number)
    public = key.read_text("utf8").strip()
    if [x.tag for x in ElementTree.fromstring(public)] != ["Modulus", "Exponent"]:
        raise ValueError("Expected a public key only")
    folder = out / channel
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / ("北极星.exe" if channel == "stable" else "北极星测试版.exe")
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    options = [str(csc), "/nologo", "/codepage:65001", "/optimize+", "/target:winexe",
               "/main:Host", "/r:Microsoft.CSharp.dll", "/define:UNIFIED", "/nowarn:0649", "/out:" + str(exe)]
    icon=folder/"polaris.ico"
    write_icon(icon,channel=="preview")
    options.append("/win32icon:"+str(icon))
    if qa:
        options += ["/define:QA28", str(HERE/"Quality.cs")]
    options.extend("/r:System." + name + ".dll" for name in
                   ("Drawing", "Security", "Windows.Forms", "Web.Extensions"))
    compiled = COMMON.copy()
    generated = f"""
using System.Reflection;
[assembly:AssemblyProduct("Polaris-{channel}")]
[assembly:AssemblyDescription("{revision}")]
[assembly:AssemblyVersion("{number}.0")]
[assembly:AssemblyInformationalVersion("{number}")]
static class Build {{
    public const string Channel="{channel}",Number="{number}",Commit="{revision}";
    public const string PublicKey={json.dumps(public)};
}}
"""
    if channel == "stable":
        compiled += ENGINE
        options.extend("/r:" + str(csc.parent / "WPF" / (lib + ".dll"))
                       for lib in ("WindowsBase","UIAutomationClient","UIAutomationTypes"))
        options.append("/define:LAB17;LAB18;LAB19;LAB21;LAB22")
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(ROOT/"desktop/qianniu/probe.ps1"), "-BuildObserver"], check=True)
        sources = {"policy19.py": policy(),
                   "Observer.exe": (ROOT/"build/Qianniu/Observer.exe").read_bytes()}
        for src in SOURCES:
            f = ROOT / "desktop" / (src+".py")
            sources[f.name] = f.read_bytes()
        names, hashes = [], []
        for name, content in sources.items():
            target = folder / ("resource-"+name)
            target.write_bytes(content)
            options.append(f"/resource:{target},{name}")
            names.append(json.dumps(name))
            hashes.append(json.dumps(hashlib.sha256(content).hexdigest()))
        generated += ('static class Bundle {public static readonly string[] Names={' +
                      ','.join(names) + '}, Hashes={' + ','.join(hashes) + '};}')
    else:
        options.append("/define:PREVIEW")
    source = folder / "Build.cs"
    source.write_text(generated, "utf8")
    subprocess.run(options + [str(source)] + [str(ROOT/"desktop"/(x+".cs")) for x in compiled], check=True)
    result = subprocess.run([str(exe),"--self-test"], creationflags=subprocess.CREATE_NO_WINDOW,
                            timeout=45, cwd=folder,
                            env=dict(os.environ, POLARIS_QA_PATH=str(out)) if qa else None)
    if result.returncode:
        raise ValueError(f"{channel} self-test failed: {result.returncode}")
    print(channel, number, hashlib.sha256(exe.read_bytes()).hexdigest())
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=["stable","preview","both"], default="both")
    parser.add_argument("--out", type=Path, default=ROOT/"build/unified")
    parser.add_argument("--commit", default=None, help="For exported source without .git")
    args = parser.parse_args()
    revision = args.commit or subprocess.check_output(["git","rev-parse","HEAD"], cwd=ROOT, text=True).strip()
    for c in (["preview","stable"] if args.channel=="both" else [args.channel]):
        build(c, args.out.resolve(), revision)
