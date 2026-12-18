"""Ed25519 trust anchor is provisioned separately from the release channel."""

import base64
import hashlib
import io
import json
import os
import re
import stat
import zipfile

from cryptography.exceptions import InvalidSignature

MAX_BYTES = 8 * 1024 * 1024
MANDATORY = {
    "polaris/__main__.py",
    "polaris/__init__.py",
    "polaris/selfcheck.py",
    "uv.lock",
    "pyproject.toml",
}
APP = "polaris-client/win-x64/runtime-1"


def version_tuple(s):
    if not isinstance(s, str) or not re.fullmatch(
        r"(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}", s, re.ASCII
    ):
        raise ValueError("version")
    return tuple(map(int, s.split(".")))


def canonical(meta):
    return json.dumps(meta, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sign_package(key, build, version, raw):
    meta = {
        "app": APP,
        "build": build,
        "version": version,
        "schema": 2,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    return {**meta, "signature": base64.b64encode(key.sign(canonical(meta))).decode("ascii")}


def validate_header(public, meta):
    if not isinstance(meta, dict) or set(meta) != {
        "app",
        "build",
        "version",
        "schema",
        "size",
        "sha256",
        "signature",
    }:
        raise ValueError("fields")
    unsigned = meta.copy()
    try:
        signature = base64.b64decode(unsigned.pop("signature"), validate=True)
        public.verify(signature, canonical(unsigned))
    except (InvalidSignature, TypeError, ValueError) as exc:
        raise ValueError("signature") from exc
    version_tuple(meta["version"])
    if (
        meta["app"] != APP
        or meta["schema"] != 2
        or type(meta["size"]) is not int
        or not 0 < meta["size"] <= MAX_BYTES
        or not re.fullmatch("[a-f0-9]{40}", meta["build"])
        or not re.fullmatch("[a-f0-9]{64}", meta["sha256"])
    ):
        raise ValueError("incompatible")


def check_package(public, meta, raw):
    validate_header(public, meta)
    if len(raw) != meta["size"] or hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("checksum")
    result = {}
    seen = set()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        if len(infos) > 1024 or sum(f.file_size for f in infos) > MAX_BYTES * 4:
            raise ValueError("limits")
        for f in infos:
            name = f.filename
            parts = name.split("/")
            if (
                name != f.orig_filename
                or name.casefold() in seen
                or stat.S_IFMT(f.external_attr >> 16) not in (0, stat.S_IFREG)
                or not (
                    parts[0] in ("skills", "polaris")
                    and len(parts) > 1
                    or name in ("uv.lock", "pyproject.toml", "station.py")
                )
                or any(
                    not re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_.-]{0,90}", part)
                    or part.endswith(".")
                    or part == "__pycache__"
                    or re.fullmatch(
                        "aux|prn|nul|con|com[0-9]|lpt[0-9]", part.split(".")[0], re.IGNORECASE
                    )
                    for part in parts
                )
            ):
                raise ValueError("unsafe path")
            seen.add(name.casefold())
            result[name] = z.read(f)
    if not MANDATORY <= result.keys():
        raise ValueError("missing files")
    return result


def check_files(root, files):
    if root.is_symlink() or os.path.isjunction(root):
        raise ValueError("link")
    for rel, raw in files.items():
        p = root / rel
        if not p.is_file() or p.is_symlink() or p.read_bytes() != raw:
            raise ValueError("installed files differ")
    for sub in ("skills", "polaris"):
        for path in (root / sub).rglob("*"):
            rel = path.relative_to(root)
            if path.is_symlink() or os.path.isjunction(path):
                raise ValueError("link")
            if not path.is_file() or "__pycache__" in rel.parts and path.suffix == ".pyc":
                continue
            if rel.as_posix() not in files:
                raise ValueError("unsigned file")
    for path in root.iterdir():
        if path.name not in files and path.suffix.lower() in (
            ".py",
            ".pyd",
            ".pyc",
            ".dll",
            ".pth",
        ):
            raise ValueError("unsigned root file")
