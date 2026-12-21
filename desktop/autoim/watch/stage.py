"""Package only the reviewed pure helpers. Never import the upstream controller."""
import ast
import hashlib
from pathlib import Path
import shutil

here = Path(__file__).resolve().parent
repo = here.parents[2]
commit = "4f46c9c0feded9f4cd1a3f30b0733fbb6eafcd5e"
up = repo / ".tools/autoim" / ("AutoIM-" + commit)
dest = repo / "build/autoim/watch"
dest.mkdir(parents=True,exist_ok=True)
code = f"""# Adapted from https://github.com/cwjcw/AutoIM/tree/{commit}/src/autoim/wecom
# Apache-2.0. Selected original definitions only. Imports narrowed by Polaris.
from __future__ import annotations
import re, unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import numpy as np
import cv2
from autoim.wecom.visual_layout import Box, contours
from autoim.wecom.visual_messages import VisibleMessageObservation, OcrDisposition
"""
for fn, sha, keep in [
    ("visual_b2","8C87B75672BAD2D85F4C487ED62F2F1B0C11BADC56F7823DED3AFAE0E39A335D",
     {"B2Badge","unread_badges"}),
    ("visual_observation","078504187F53A3959992D95F7FDEC9154EDF6B535A3470E0EC911B6840B70D75",{"_group_senders"}),
    ("visual_monitor","6C81487D864E7FF55DCFF0AAF12D1949152306CB899766CCE057F2BC36EF849D",
     {"MonitoredMessage","_key","_text_key","_thumbnail","_different","_message_match","_motion"})]:
    raw = (up / "src/autoim/wecom" / (fn+".py")).read_bytes()
    if hashlib.sha256(raw).hexdigest().upper()!=sha:
        raise ValueError(fn)
    src = raw.decode("utf8")
    lines = src.splitlines(keepends=True)
    code += "\n# "+fn+".py\n"
    for part in ast.parse(src).body:
        if getattr(part,"name",None) in keep:
            keep.remove(part.name)
            start=min(x.lineno for x in [part,*part.decorator_list])
            code += "\n"+"".join(lines[start-1:part.end_lineno])
    if keep:
        raise RuntimeError(keep)
(dest/"autoim_parts.py").write_text(code,encoding="utf8")
shutil.copyfile(up/"LICENSE",dest/"LICENSE-AutoIM.txt")
for name in ["watch.py","verify_watch.py","verify_frames.py","verify_media.py","Watch.cs"]:
    shutil.copy2(here/name,dest/name)
