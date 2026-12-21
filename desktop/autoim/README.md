# AutoIM 企业微信只读对照工具

> B 工位日常使用[北极星桌面端 0.11.0 内置观察](station/README.md)。以下说明仅适用于原来的独立对照程序，固定窗口尺寸的要求只针对该旧版。

测试入口为 `AutoIMTest.exe`，与北极星正式程序分开运行。用户手动打开「北极星测试群」，保持 1080 × 760 客户区、96 DPI、原有左右栏布局。启动后读两帧，间隔约 2.5 秒。两轮完成即停止，可再次手动运行。关闭窗口不会设置驻留或自启动。

## 数据路径

- [上游固定版本](https://github.com/cwjcw/AutoIM/tree/4f46c9c0feded9f4cd1a3f30b0733fbb6eafcd5e) 采用 Apache-2.0。仅取未改动的 `vision.py`、`wecom/visual_{layout,ocr,time,files,history,messages}.py`。两个包初始化文件为空。不载入上游主界面、会话控制器、数据库或发信模块。
- `Check.cs` 复用 `desktop/wecom/Window.cs`。只允许当前登录会话里可见且唯一的 WXWork 主窗口 WeWorkWindow。PrintWindow 在本机内存中绘制该窗口，按校准坐标经子进程标准输入传递标题和聊天区两块像素。无桌面截图文件。窗口尺寸变动、最小化或锁屏时停止。
- `probe.py` 先识别标题，去空白并做 NFKC 规范化，只接受单段「北极星测试群」且分数至少 0.85。标题不通过就跳过聊天区 OCR。标题不能唯一标识同名群，布局有变动时应停止并重新标定。
- 原流程按 [visual_observation.py](https://github.com/cwjcw/AutoIM/blob/4f46c9c0feded9f4cd1a3f30b0733fbb6eafcd5e/src/autoim/wecom/visual_observation.py#L446-L455) 调用 find_containers、LocalTextRecognizer.read 和 analyze_messages，使用预先标定的 C2 区域。统计入站 TEXT 候选的整条文本命中，未确认发件人身份。
- 补读是本地加的独立试验。仅对没有正文的入站 UNKNOWN / OCR_UNCERTAIN 小框调用同一个识别器的 single_line 模式。只统计完整读到「1」且分数至少 0.70 的情况，不覆盖原结果。分数不代表正确率。
- 结果文件 `result.json` 仅保存状态、计数、标记位、分数和耗时。standard 和 extra 为原流程及额外命中的位掩码，1、2、4、8 依次表示数字 1、北极星只读测试01、02、03。baseMs 包含标题核验，allMs 加上补读，elapsedMs 再加上新建 Python 进程及加载模型等开销。每帧独立，没有跨帧去重。

## 本地复测

A 的 `.tools/autoim` 保存下载的 upstream.zip、展开的上游源码、从 uv.lock 提取的 visual.lock.txt 和本次使用的 autoim-runtime.zip。未入库。运行环境是 CPython 3.12.16、RapidOCR 3.4.2、ONNX Runtime 1.32.0 及随包模型。先运行 `desktop\autoim\build.ps1`，它需要现有的归档，校验归档摘要，在 build/autoim 构建并以模拟数据和空白帧进行自检。自检不取实际窗口。

B 目录为 `C:\ProgramData\Polaris-B\AutoIM`。应以普通员工账号手动启动。部署账号预建结果文件，仅赋予该员工对这个文件的写权限，代码和模型保持只读执行。不要将真实群用于此项试验。
