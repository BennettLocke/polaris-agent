from pathlib import Path
import re
import unittest

BASE=Path(__file__).resolve().parents[2]


class HostTests(unittest.TestCase):
    def test_client_only_and_scaling(self):
        pane=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        self.assertIn("WCA9",pane)
        self.assertIn("listBox",pane)
        self.assertIn("targetX",pane)
        self.assertNotRegex(pane,r"(?i)MoveWindow|SetWindowPos|ShowWindow|SW_MAXIMIZE|CopyFromScreen|y>733")

    def test_review_does_not_switch_groups(self):
        cs=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        body=cs.split("void Navigate(",1)[1].split("void RenderText",1)[0]
        for key in ('"checking"','"blind"'):
            self.assertIn(key,body,key)
            self.assertLess(body.index(key),body.index("SelectLabel"))
        for key in ('"holes"+n','"total"+n',"resolved"):
            self.assertIn(key,cs,key)

    def test_return_guard(self):
        cs=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        for guard in ("0x020A","scanGroup","scanStart","scanInput","backHome","backMove",
                      "WindowFromPoint","poll.Checked","StopPolling","scanDown","win.Same()"):
            self.assertIn(guard,cs,guard)
        self.assertNotRegex(cs,r"(?i)SendInput|keybd_event|mouse_event|SetCursorPos|SetForegroundWindow")

    def test_main_shell(self):
        src=(BASE/"Polaris.cs").read_text("utf8")
        self.assertIn("new Watch(",src)
        self.assertIn("reader.Block()",src)
        self.assertIn("reader.Shutdown()",src)
        self.assertIn("ReaderAllowed",src)
        self.assertNotIn("Watch.exe",src)
        self.assertIn("INTEGRATED",(BASE/"build.ps1").read_text("utf8"))

    def test_group_management_and_archive(self):
        pane=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        self.assertNotIn("3-r.group",pane)
        self.assertIn("r.targetGroup",pane)
        self.assertIn("EnabledGroup(r.group)",pane)
        self.assertIn("EnabledGroup(r.targetGroup)",pane)
        self.assertIn("GroupManager",pane)
        self.assertIn("BrowseArchive",pane)
        book=(BASE/"autoim/station/Groups.cs").read_text("utf8")
        for tag in ("DataProtectionScope.CurrentUser","ProtectedData.Protect","File.Replace",
                    "groups.dat","--archive","StandardInput","WeWindow.Unlocked","CloseArchive"):
            self.assertIn(tag,book)
        self.assertNotRegex(book,"SendInput|SendMessage|Clipboard|System.Net|keybd_event|mouse_event")
        self.assertNotIn("histories",book.split("class PageResult")[1].split("}")[0])

    def test_judgment_only(self):
        pane=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        group=(BASE/"autoim/station/Groups.cs").read_text("utf8")
        watch=(BASE/"autoim/watch/Watch.cs").read_text("utf8")
        self.assertIn("priorityPick",pane)
        self.assertIn("ReplyStatus",pane)
        self.assertIn("staff",group)
        self.assertIn("POLARIS_OBSERVE_MINUTES",watch)
        self.assertIn("SetRuleMinutes",(BASE/"Polaris.cs").read_text("utf8"))
        self.assertNotRegex((BASE/"autoim/station/advice.py").read_text("utf8"),
                            r"ctypes|subprocess|requests|socket|SendMessage|\.send\(")

    def test_preview_is_only_a_read_only_view(self):
        pane=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        host=(BASE/"autoim/watch/Watch.cs").read_text("utf8")
        worker=(BASE/"autoim/station/integrated.py").read_text("utf8")
        code=(BASE/"autoim/station/rehearsal.py").read_text("utf8")
        self.assertIn("POLARIS_PREVIEW",host)
        self.assertIn("previewOpt.Checked",pane)
        self.assertIn("previewOpt.Enabled=false",pane)
        self.assertIn("shownDraft",pane)
        self.assertIn("box.ReadOnly=true",pane)
        saved=host.split("void Save(string state)")[1].split("static int N")[0]
        self.assertNotRegex(saved,"preview|draft|suggestion")
        self.assertLess(worker.index('pipe.read(1)'),worker.index("preview.step("))
        self.assertNotRegex(code,"(?i)pyautogui|ctypes|SendInput|SendKeys|clipboard|http://|subprocess|mimo_api_key")
        self.assertNotIn("HTTPSConnection",code)
        relay=(BASE/"autoim/station/https_preview.py").read_text("utf8")
        self.assertIn("HTTPSConnection(HOST",relay)
        self.assertNotRegex(relay,r"allow_redirects|sender_name|\.sqlite|cv2|subprocess")

    def test_readonly(self):
        self.assertTrue((BASE/"autoim/station/Pane.cs").exists())
        pane=(BASE/"autoim/station/Pane.cs").read_text("utf8")
        self.assertRegex(pane,"WindowFromPoint")
        self.assertIn("GetLastInputInfo",pane)
        self.assertIn("SequenceEqual",pane)
        self.assertIn("poll.Checked",pane)
        self.assertNotRegex(pane,r"(?i)SendKeys|Clipboard|SetCursorPos|SendInput|mouse_event|keybd_event|WM_CHAR|WM_KEY|System\.Net|SetForegroundWindow")
        self.assertNotRegex(pane,r"(?i)(File\.Write|\.Serialize\()")
        shared=(BASE/"autoim/watch/Watch.cs").read_text("utf8")
        save=shared.split("void Save(string state)")[1].split("static int N")[0]
        self.assertNotRegex(save,"histories|\\.local|\\.text|sample")


if __name__=="__main__":
    unittest.main()
