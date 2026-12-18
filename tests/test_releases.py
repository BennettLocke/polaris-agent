import io
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desktop.release import check_files, check_package, sign_package, version_tuple


def make(extra="skills/test/manifest.yaml"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in (
            "polaris/__main__.py",
            "polaris/__init__.py",
            "polaris/selfcheck.py",
            "uv.lock",
            "pyproject.toml",
            extra,
        ):
            z.writestr(n, "v")
    return buf.getvalue()


def test_integrity(tmp_path):
    key = Ed25519PrivateKey.generate()
    package = make()
    meta = sign_package(key, "a" * 40, "0.5.0", package)
    data = check_package(key.public_key(), meta, package)
    assert "uv.lock" in data
    for path, item in data.items():
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(item)
    check_files(tmp_path, data)
    (tmp_path / "polaris/extra.py").write_bytes(b"not signed")
    with pytest.raises(ValueError):
        check_files(tmp_path, data)
    for body, manifest in [
        (package + b"a", meta),
        (package, {**meta, "version": "1.0.0"}),
        (package, {**meta, "build": "b" * 40}),
    ]:
        with pytest.raises(ValueError):
            check_package(key.public_key(), manifest, body)
    with pytest.raises(ValueError):
        check_package(Ed25519PrivateKey.generate().public_key(), meta, package)


@pytest.mark.parametrize(
    "path",
    [
        "../escape",
        "polaris/../run.py",
        "skills/aux.md",
        "polaris/name:stream",
        "polaris/a\\..\\b",
        "skills/x.",
        "polaris/__MAIN__.py",
        "C:/windows/a",
        "desktop/worker.py",
        ".venv/Scripts/python.exe",
    ],
)
def test_invalid_zip(path):
    k = Ed25519PrivateKey.generate()
    data = make(path)
    with pytest.raises(ValueError):
        check_package(k.public_key(), sign_package(k, "c" * 40, "0.5.0", data), data)


def test_version_order():
    assert version_tuple("0.10.1") > version_tuple("0.9.9")
    for s in ("0.1", "1.0.2.exe", "1.02.1", None):
        with pytest.raises(ValueError):
            version_tuple(s)
