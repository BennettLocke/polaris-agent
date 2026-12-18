"""Enforce a physical boundary between the read-only viewer and every reply tool."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "desktop" / "wecom"


def test_reader_import_allowlist():
    code = "\n".join(p.read_text("utf8") for p in ROOT.glob("*.cs"))
    imports = set(re.findall(r'(?s)\[DllImport\("([^"]+)".*?extern\s+\w+\s+(\w+)\(', code))
    expected = {
        "SetProcessDPIAware",
        "EnumWindows",
        "GetClientRect",
        "IsWindowVisible",
        "IsIconic",
        "GetWindowThreadProcessId",
        "GetClassName",
        "GetDpiForWindow",
        "PrintWindow",
        "OpenInputDesktop",
        "CloseDesktop",
    }
    assert imports == {("user32.dll", item) for item in expected}
    assert not re.search(
        r"(?i)(System\.Net|System\.Reflection\.Assembly\.Load|SendKeys|Clipboard\.|CopyFromScreen|"
        r"SetForegroundWindow|SendMessage|PostMessage|SendInput|keybd_event|mouse_event|"
        r"Process\.Start|Device\.dpapi|desktop\.key|token|https?:|\.Save\(|\.InvokePattern)",
        code,
    )


def test_reader_output_allowlist():
    code = "\n".join(p.read_text("utf8") for p in ROOT.glob("*.cs"))
    assert re.findall(r"\bFile\.(\w+)\(", code).count("WriteAllText") == 1
    assert "File.WriteAllText(StateFile,json.Serialize(data)" in code
    report = code.split("void Report(", 1)[1].split("void Clear(", 1)[0]
    for forbidden in ("preview", ".rows", "Visible", "Guard.Group", ".Text", "Bitmap"):
        assert forbidden not in report
