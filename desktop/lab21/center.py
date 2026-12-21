"""A and the web admin use the same knowledge source."""

import webbrowser

URL = "https://ai.513sjbz.com/admin/polaris#knowledge"


def open_center(parent=None):
    if not webbrowser.open(URL, new=2):
        from tkinter import messagebox

        messagebox.showinfo("北极星知识库", "请在浏览器打开\n" + URL, parent=parent)


if __name__ == "__main__":
    open_center()
