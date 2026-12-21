import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "desktop" / "uia"


def test_probe_is_read_only_and_has_no_ocr_fallback():
    source = "\n".join(p.read_text("utf8") for p in ROOT.glob("*.cs"))
    assert "UIA2Automation()" in source and "UIA3Automation()" in source
    assert "WeWorkWindow" in source and '"WXWork"' in source
    assert not re.search(
        r"(?i)(PrintWindow|CopyFromScreen|Bitmap|OcrEngine|Clipboard\.|SendKeys|SendMessage|"
        r"PostMessage|SendInput|SetForegroundWindow|SetFocus|Process\.Start|System\.Net|"
        r"mouse_event|keybd_event|\.Focus\(|\.Invoke\(|\.Scroll\(|\.Click\(|\.SetValue\(|"
        r"WriteProcessMemory|OpenProcess\(|ReadProcessMemory|LoadLibrary|wecom-status\.json)",
        source,
    )


def test_report_only_has_counters_flags_and_state_codes():
    code = (ROOT / "Probe.cs").read_text(encoding="utf8")
    schema = code.split("sealed class Evidence {", 1)[1].split("}", 1)[0]
    names = re.findall(r"public (\w+)", schema)
    assert names == ["int", "bool", "string"]
    assert 'string state="pending"' in schema
    assert "if(!e.title)return 0;" in code
    assert "if(e.title)" in code
    assert "if(!fixture" in code
    assert "if(!fixture && Read(()=>el.IsOffscreen))" in code
