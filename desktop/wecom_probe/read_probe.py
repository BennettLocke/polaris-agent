"""One shot. Limit upstream UIA to a preselected handle and the current page."""

import json
import re
import sys
import time
import unicodedata

import uiautomation as auto
import wecom_automation
from wecom_automation import api
from wecom_automation._core import ElementNotFound, WorkWxHandler

auto.Logger.SetLogFile("")


class WrongChat(Exception):
    pass


class VisibleList:
    """Restrict access to Exists/GetChildren; the UIA object cannot receive wheel calls."""

    def __init__(self, obj, valid):
        self.control = obj
        self.valid = valid
        self.reads = 0
        self.exists = False

    def Exists(self, *args):
        self.exists = self.control.Exists(*args)
        return self.exists

    def GetChildren(self):
        if self.reads or not self.valid():
            raise WrongChat
        self.reads += 1
        return self.control.GetChildren()


class BoundWindow:
    def __init__(self, root, valid):
        self.root = root
        self.valid = valid
        self.messages = None

    def Control(self, **criteria):
        if criteria not in (
            {"searchDepth": 30, "Name": "chat_head_view"},
            {"searchDepth": 30, "SubName": "聊天信息"},
        ):
            raise WrongChat
        return self.root.Control(**criteria)

    def ListControl(self, **criteria):
        if criteria != {"Name": "消息", "searchDepth": 30}:
            raise WrongChat
        self.messages = VisibleList(self.root.ListControl(**criteria), self.valid)
        return self.messages


class Connected(WorkWxHandler):
    def __init__(self, root):
        super().__init__(search_timeout=0.7)
        self.root = root
        self.win_wechat = BoundWindow(root, self.valid)
        self.permitted = False

    def ensure_window(self):
        # Never call the original connector. It is not part of this build.
        if self.root is None:
            raise WrongChat
        return self.win_wechat

    def valid(self):
        return self.permitted and title_ok(api.get_session_name())


def tight(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def title_ok(value):
    return bool(re.fullmatch(r"北极星测试群(?:\(\d{1,5}\))?", tight(value)))


def read(handle, pid, fixture):
    d = {
        "status": "starting",
        "pidMatch": False,
        "nodes": -1,
        "title": False,
        "listed": False,
        "attempted": False,
        "pages": 0,
        "records": 0,
        "mask": 0,
    }
    root = auto.ControlFromHandle(handle)
    if root is None or root.ProcessId != pid or (not fixture and root.ClassName != "WeWorkWindow"):
        d["status"] = "window_changed"
        return d
    d["pidMatch"] = True
    d["nodes"] = len(root.GetChildren())
    handler = Connected(root)
    api._work_wx = handler
    handler.permitted = d["title"] = title_ok(wecom_automation.get_session_name())
    d["attempted"] = True
    try:
        rows = wecom_automation.get_chat_msg(sub_num=50, use_elements=True)
        if not handler.valid():
            raise WrongChat
        for row in rows:
            body = tight(row.get("message"))
            if body == "北极星只读测试01":
                d["mask"] |= 1
            if body == "北极星只读测试02":
                d["mask"] |= 2
        d["records"] = len(rows)
        d["status"] = "both" if d["mask"] == 3 else "partial" if d["mask"] else "no_markers"
    except ElementNotFound:
        d["status"] = "no_message_list"
    except WrongChat:
        d["status"] = "title_unconfirmed"
    finally:
        obj = handler.win_wechat.messages
        if obj is not None:
            d.update(listed=obj.exists, pages=obj.reads)
    return d


def main():
    result = {"version": wecom_automation.__version__, "runs": []}
    try:
        test, pid, real, real_pid = map(int, sys.argv[1:])
        result["fixture"] = read(test, pid, True)
        if result["fixture"]["status"] == "both" and real:
            for i in range(2):
                if i:
                    time.sleep(1.5)
                result["runs"].append(read(real, real_pid, False))
        result["state"] = "done" if result["fixture"]["status"] == "both" else "fixture_failed"
    except Exception as ex:  # noqa: BLE001 - relay only the exception class, never client data
        result["state"] = "error_" + type(ex).__name__
    print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
