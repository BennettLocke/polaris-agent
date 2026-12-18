"""Build a deterministic source bundle locally. Signing key never leaves A."""

import argparse
import io
import json
import os
import subprocess
import tomllib
import zipfile
from pathlib import Path

import win32crypt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from release import check_package, sign_package


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("commit")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    root = Path(os.environ["LOCALAPPDATA"]) / "Polaris" / "release-signing"
    root.mkdir(exist_ok=True, parents=True)
    private = root / "signing.dpapi"
    if args.initialize:
        secret = Ed25519PrivateKey.generate().private_bytes_raw()
        with private.open("xb") as f:
            f.write(win32crypt.CryptProtectData(secret, "Polaris release", None, None, None, 1))
    key = Ed25519PrivateKey.from_private_bytes(
        win32crypt.CryptUnprotectData(private.read_bytes(), None, None, None, 1)[1]
    )
    dest = Path("local/releases")
    dest.mkdir(parents=True, exist_ok=True)
    pub = dest / "publisher.pub"
    if pub.exists() and pub.read_bytes() != key.public_key().public_bytes_raw():
        raise ValueError("Signing identity changed")
    pub.write_bytes(key.public_key().public_bytes_raw())
    sha = git("rev-parse", "--verify", args.commit + "^{commit}").decode().strip()
    paths = (
        git(
            "ls-tree",
            "-r",
            "--name-only",
            sha,
            "--",
            "polaris",
            "skills",
            "uv.lock",
            "pyproject.toml",
            "station.py",
        )
        .decode()
        .splitlines()
    )
    version = tomllib.loads(git("show", sha + ":pyproject.toml").decode())["project"]["version"]
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        for path in sorted(paths):
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(
                info,
                git("show", sha + ":" + path),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )
    raw = bundle.getvalue()
    meta = sign_package(key, sha, version, raw)
    files = check_package(key.public_key(), meta, raw)
    if ('__version__ = "' + version + '"') not in files["polaris/__init__.py"].decode():
        raise ValueError("Version mismatch")
    (dest / (sha + ".zip")).write_bytes(raw)
    (dest / (sha + ".json")).write_text(json.dumps(meta, indent=2), encoding="utf8")
    print(version, sha, len(files), len(raw), meta["sha256"])


if __name__ == "__main__":
    main()
