# wecom-automation 只读能力验证

目标是单独验证 [wecom-automation 0.2.1](https://pypi.org/project/wecom-automation/0.2.1/) 能否从已登录的 Windows 企业微信中读取现有测试消息。程序不会调用客服处理、发消息或切换群。

## 验证边界

- 使用 PyPI 发行包，校验 SHA-256 后直接选取原有 19 个 WorkWxHandler 方法、两个公共读取函数和解析辅助代码。参考[上游源码](https://github.com/nfsqking/wecom-automation/blob/71c3f90961a110dad0e83bae7547389cedf59cee/src/wecom_automation/_core.py)。MIT 许可在输出目录一同分发。
- 保留 `get_session_name()` 及 `get_chat_msg(sub_num=50, use_elements=True)` 的上游实现。窗口连接替换为只接收现有窗口句柄的适配器，真实消息列表仅允许查询是否存在、在确认标题后读取一页。列表适配器不提供滚轮操作。没有包含上游默认连接器、进程修改、数据库模块、发送功能或 OCR。
- 消息仅用于本机内存比对，输出只有程序版本、返回状态、控件是否存在、记录数量与标记命中位。值 1 表示 01，2 表示 02，3 表示两条都命中。对照样例和真实结果分开统计。
- 上方的样例来自本地 WinForms 的模拟消息列表，保证相同程序与同一交互桌面能读到原生 UIA 控件。只有此项通过才运行两轮企业微信检测。标题不匹配时仍可检测目标列表是否存在，但不会读取其子项。
- 此测试只适用于不修改客户端、不读数据库且不移动界面的 UIA 读取方式。不能据此推断项目所有模式的可用性。

## 复测

在交互式 Windows 桌面执行 `desktop\wecom_probe\build.ps1`。输出目录为 build/wecom-probe，构建程序只用虚构数据。将 WeComTest.exe 和 runtime 目录一同放入测试目录。由维护账号预建 result.json，仅给员工账号此文件写权限，其余文件只需读和执行。用平时账号打开测试群「北极星测试群」，保持「北极星只读测试01」和「北极星只读测试02」可见。运行 WeComTest.exe，等候下方实际结果。无需管理员权限。关闭后不驻留。
