"""Operator-only HTTPS publication. No remote connection unless --upload is set."""
import argparse
import hashlib
import json
import re
import subprocess
import uuid

from build import build, HERE, ROOT
from publish import git


def inventory(directory, channel, commit):
    manifest = directory / "latest.json"
    data = json.loads(manifest.read_text("utf8"))
    if (data["channel"] != channel or data["commit"] != commit or not data["signature"]
            or not re.fullmatch("[a-f0-9]{64}", data["sha"])):
        raise ValueError("Unexpected release manifest")
    binary = directory / (data["sha"] + ".exe")
    if binary.stat().st_size != data["size"] or hashlib.sha256(binary.read_bytes()).hexdigest() != data["sha"]:
        raise ValueError("Unexpected release payload")
    files = [binary, manifest]
    (directory / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files),
        encoding="ascii", newline="\n")
    return files


def upload(host, channel, files):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", host):
        raise ValueError("Use a configured SSH host alias")
    base = "/srv/downloads/polaris-agent/" + channel
    for path in files:  # immutable binary first, atomic manifest switch last
        tmp = base + "/." + uuid.uuid4().hex
        subprocess.run(["scp", "-B", str(path), host + ":" + tmp], check=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        command = (f"echo '{digest}  {tmp}' | sha256sum -c - && "
                   f"chmod 644 {tmp} && mv -f {tmp} {base}/{path.name}")
        subprocess.run(["ssh", "-oBatchMode=yes", host, command], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("channel", choices=["stable", "preview"])
    parser.add_argument("--upload", metavar="SSH_ALIAS")
    args = parser.parse_args()
    if git(ROOT, "status", "--porcelain"):
        raise ValueError("Commit and verify the release first")
    commit = git(ROOT, "rev-parse", "HEAD").decode()
    target = ROOT / "build" / "https" / commit
    exe = build(args.channel, target / "compile", commit)
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", str(HERE / "sign.ps1"), "sign", "-Channel", args.channel,
                    "-Exe", str(exe), "-Output", str(target), "-Commit", commit], check=True)
    directory = target / args.channel
    files = inventory(directory, args.channel, commit)
    print(directory)
    if args.upload:
        upload(args.upload, args.channel, files)


if __name__ == "__main__":
    main()
