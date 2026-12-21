"""Exercise recovery classification with generated inputs only."""

import runpy
import sys
from pathlib import Path

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(base / "desktop/sendtest"))
from test_inspect02 import sample, t

r = runpy.run_path(str(base / "build/Lab17/inspect17.py"))
t.ROUTE = r["ROUTE"]
t.MARKERS = r["MARKERS"]
ocr = t.w.LocalTextRecognizer()
for body, allowed in [
    (None, "ready"),
    ("", "empty"),
    ("预留客户文字", "other"),
    ("北极星发送测试45", "other"),
    ("北极星发送测试4", "prefix"),
    ("发送测试44", "suffix"),
    ("4", "suffix"),
    ("5", "other"),
]:
    kw = {} if body is None else {"body": body}
    frame = sample("E" if body == "" else "D", 6, **kw)
    result = r["draft_status"](frame, ocr, 6)
    print(result, flush=True)
    assert result.split("-")[0] == allowed
    assert r["draft_status"](frame, ocr, 7) == "title"
print("recovery tests passed")
