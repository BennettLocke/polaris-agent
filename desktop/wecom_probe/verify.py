"""Run with the self-contained test Python. Only synthetic values here."""

import inspect
import unittest

import read_probe as reader
from wecom_automation import api


class Node:
    def __init__(self, label):
        self.Name = label

    def GetChildren(self):
        return []

    def Exists(self, *args):
        return True


class ListFixture(Node):
    def __init__(self):
        super().__init__("消息")
        self.reads = 0
        self.moved = False

    def GetChildren(self):
        self.reads += 1
        return [Node("测试 2026-12-19 10:11:12 北极星只读测试0" + str(i)) for i in (1, 2)]

    def WheelUp(self, *args, **kwargs):
        self.moved = True


class Checks(unittest.TestCase):
    def test_no_session(self):
        real = ListFixture()
        protected = reader.VisibleList(real, lambda: False)
        self.assertTrue(protected.Exists(1))
        with self.assertRaises(reader.WrongChat):
            protected.GetChildren()
        self.assertEqual(real.reads, 0)

    def test_upstream(self):
        real = ListFixture()
        view = reader.VisibleList(real, lambda: True)
        handler = reader.Connected(None)
        handler.ensure_window = lambda: None
        handler.win_wechat = type("Window", (), {"ListControl": lambda self, **kw: view})()
        api._work_wx = handler
        rows = api.get_chat_msg(sub_num=50, use_elements=True)
        self.assertEqual([r["message"] for r in rows], ["北极星只读测试01", "北极星只读测试02"])
        self.assertFalse(real.moved)
        self.assertEqual(real.reads, 1)
        self.assertFalse(hasattr(handler, "send_message"))
        self.assertNotIn("activate", inspect.getsource(handler.ensure_window))
        self.assertFalse(hasattr(view, "WheelUp"))


if __name__ == "__main__":
    unittest.main()
