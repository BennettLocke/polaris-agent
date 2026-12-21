"""Build nine local artificial frames. No interactive windows."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, "../../../desktop/sendtest")
sys.path.insert(0, str(Path.cwd()))
from test_inspect02 import encode, packet, sample, t

lab = Path("../../Lab17")
r = runpy.run_path(str(lab / "inspect17.py"))
t.ROUTE = r["ROUTE"]
t.MARKERS = r["MARKERS"]
for f in ("E0", "D0", "V0", "L25", "S28", "F28", "Q28", "R3", "R1"):
    i = int(f[1:])
    data = (
        (bytes((82, i)) + encode(sample("E", 0, wrong=i).pixels, 96))
        if f.startswith("R")
        else packet(f[0], i)
    )
    (lab / ("sample-" + f + ".frame")).write_bytes(data)
