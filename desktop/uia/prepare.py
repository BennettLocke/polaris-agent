"""Stage just the FlaUI .NET 4.8 assemblies for the UIA read-only check."""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".tools/uia-research/packages"
OUT = ROOT / "build/uia"
PACKAGES = [
    (
        "FlaUI.Core",
        "5.0.0",
        "net48",
        "191cc65ea82036b77f1872e6d4ebf743d3d120895bba2fa5248d126cd6f568a7",
    ),
    (
        "FlaUI.UIA2",
        "5.0.0",
        "net48",
        "b17a549809c17cdc9d8eee450d145bb73a4caf7228c4af17d28c42316ce0d3ac",
    ),
    (
        "FlaUI.UIA3",
        "5.0.0",
        "net48",
        "d5d2e083539a04bf6c9053781dfd47332854a76faeb8e9c3c68cc82109f711f2",
    ),
    (
        "Interop.UIAutomationClient",
        "10.19041.0",
        "net45",
        "0d2ed17db2cb13a262f0580ab992db87577651c25a9899053df4114b4d9ff3b1",
    ),
]


def stage():
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, ver, framework, digest in PACKAGES:
        key = name.lower()
        file = CACHE / f"{key}.{ver}.nupkg"
        if not file.exists():
            url = f"https://api.nuget.org/v3-flatcontainer/{key}/{ver}/{file.name}"
            with urllib.request.urlopen(url, timeout=30) as response:
                file.write_bytes(response.read(16000000))
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected package {name}")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            dll = name + ".dll"
            (OUT / dll).write_bytes(z.read(f"lib/{framework}/{dll}"))
            (OUT / (name + "-LICENSE.txt")).write_bytes(z.read("LICENSE.txt"))
        print(name, ver, framework, "verified")


if __name__ == "__main__":
    stage()
