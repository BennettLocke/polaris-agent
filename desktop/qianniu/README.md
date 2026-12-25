# 千牛首响只读观察与可选弹窗卫士

独立运行，不接入常驻企微进程。没有点击、键盘、剪贴板、发送或联网实现。启用观察也不会发消息。仅在获得工位测试许可后使用，不把本地配置、日志、账本或探针报告提交到仓库。

## 开发机构建

在仓库根目录使用 64 位 Windows PowerShell、.NET Framework 4.8 和 Windows 10/11 SDK。构建使用 csc /optimize+，自动执行 --self-test，测试用合成位图、注入式 OCR 和独立测试锁。第二条命令使用本机简体中文 OCR 识别合成验证提示，不读取桌面。

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\desktop\qianniu\probe.ps1 -BuildObserver
.\build\Qianniu\Observer.exe --ocr-test
~~~

仅取 build\Qianniu 下的 Observer.exe、observe.cmd、observe.py、safety.py、config.example.json 五个文件。不要携带之前运行留下的配置、日志和账本。工位无需 SDK，需有 Python 3.12+、简体中文 OCR 和 .NET Framework 4.8。在源码目录也可使用 probe.ps1 -Observe .\config.json -Once 临时编译观察一次。

## B 工位观察步骤

1. 将上述五个文件放进独立的用户私有可写目录，远离企微安装目录。在同一登录会话的主显示器上还原窗口。千牛工作台放左上，客服接待放左下，企微放右边。接待窗与企微边缘留出空隙。
2. 在该目录打开 PowerShell，首次运行以下命令。保留原有配置时跳过复制。

~~~powershell
.\Observer.exe --ocr-test
Copy-Item .\config.example.json .\config.json
notepad .\config.json
~~~

3. 将 enabled 改为 true，保留 dry_run 为 true。把 allow_buyers 的空数组改为只含老板淘宝小号完整昵称的 JSON 字符串数组，每个昵称用英文双引号包围。UTF-8 保存。空名单全部拦截，逐字精确匹配，不模糊放行。话术池可配置 3 至 5 条互异的非空话术。禁止填入私密信息。
4. 双击 observe.cmd 或执行下方第一条命令。另开一个 PowerShell 在同一目录执行第二条。首次检查可加 --once，每次观察后等待 5 秒再重读配置。Ctrl+C 停止，或把 enabled 改回 false 等待下轮退出。

~~~powershell
.\observe.cmd
Get-Content .\observation.jsonl -Encoding UTF8 -Tail 20 -Wait
~~~

5. 由授权人员在小号产生未读后核对 would_reply、reply、delay_seconds、buyer_hash、x/y 和 lock_acquired=false。同一昵称两小时内应为 cooldown，重启后仍有效。未命中为 not_allowed，空识别为 ocr_empty，无候选为 no_unread。window_unconfirmed 表示接待窗不唯一、未还原、与企微重叠或分屏无法确认。layout 仅针对接待窗，wecom_overlap 同时提示其他千牛窗口与企微的交叠。所有坐标均相对接待窗左上角。
6. 遇到滑块、安全验证、登录失效或连续三次运行错误，查看 halted 和 feishu 字段。告警只落盘，未推送。人工检查后才能重启。程序退出码 2 表示熔断，1 表示单次错误。单帧子进程超时 12 秒，首响观察拒绝 dry_run=false、未知字段或错误类型。

## 弹窗卫士

沿用 observe.cmd 和 observation.jsonl。每轮重读配置，关闭两个开关后退出。`popup_guard_dry_run` 独立控制弹窗卫士是否真实隐藏（默认 `true`，缺省时向后兼容跟随 `dry_run`）；阶段一仍严格禁止 `enabled=true` 且 `dry_run=false`。

| enabled | dry_run | popup_guard_enabled | popup_guard_dry_run | 行为 |
| --- | --- | --- | --- | --- |
| false | true | false | true | 默认关闭，不采集 |
| true | true | false | true | 仅首响干跑观察 |
| true 或 false | true | true | true | 弹窗卫士干跑记录 would_clean，可同时观察首响 |
| false | true 或 false | true | false | 仅隐藏命中弹窗，禁止首响 |
| true | true | true | false | 弹窗卫士真实隐藏命中干扰弹窗，首响仍严格干跑（仅记录 would_reply，绝不发消息） |
| 其他（含 enabled=true 且 dry_run=false） | | | | 拒绝配置 |

仅检查 AliWorkbench 和 AliRender 的可见、未最小化顶层窗。按窗口 DPI 换算逻辑尺寸。右半屏上部浮条要求匹配 Qt5152QWindowToolSaveBits 及扁长尺寸（`left >= width*0.4`、`top <= 180*scale`、`240 <= x <= 500`、`60 <= y <= 180`、`2 <= x/y <= 6`）；居中通知允许 `Qt5152QWindowIcon` 或 `Qt5152QWindowToolSaveBits`，需满足居中、尺寸 `260..720 × 150..500`、非主窗且标题或 OCR 命中 `消息通知 / 新订单 / 待付款`；右下超时气泡匹配 `Qt5152QWindowToolSaveBits`（高度 `>= 80*scale` 正常执行正文 OCR）并命中 `个账号 / 个联系人 / 超时 / 新消息`。接待主窗（`Reception`）、工作台主窗、大尺寸主窗（`x >= 800 || y > 500`）、企微 `WeWorkWindow`、北极星主窗及全部滑块/安全验证弹窗受硬保护永不隐藏。安全风险优先阻止整帧动作并沿用 halted 告警。真实模式（`--guard-hide`）在隐藏前二次核对内容无安全验证关键词及窗口归属，使用 SetWindowPos 隐藏且不激活，不关闭进程，并在有隐藏动作时同帧重算 `layout`/`anyOverlap` 并重新扫描接待窗 `rows`。OCR 可能误识别，窗口也可能重新出现，先在授权环境核对干跑结果。

每个受检千牛窗口写一条 decision=popup_guard 记录，含 timestamp、dry_run、popup_guard_dry_run、action、window_class、title_category、rect（主屏物理像素）、popup_type 和 reason。仅确认隐藏后写 cleaned，保护、复核失败或隐藏失败写 skipped_protected。运行 python -m pytest desktop/qianniu/test_popup_guard.py 检查配置及日志，合成窗口测试随 -BuildObserver 自动执行。

## 边界与校准

仅匹配 AliWorkbench 的 Qt5152QWindowIcon，检查主屏左下分区、逻辑尺寸、宽高比和标题。完整后台抓图仅驻留内存。先检查窗口标题和中央弹窗区域，再在接待窗左侧按 DPI 扫描红色连通域，仅识别候选行昵称条。子进程 --frame 通过私有管道交给 Python 的瞬时结果包含昵称，请勿单独运行或重定向。日志不保存原始昵称、标题、截图和聊天内容。昵称摘要仍有可关联性，按本地敏感数据管理。

ROI 依据 B 工位 2560×1440 分屏描述估算，未在 B 机验收。主题、边框、缩放、折叠侧栏、头像红色图案、消息中出现验证词或 OCR 分词都可能引起误报、漏检或误停。若小号持续无法命中，先核对窗口和候选坐标，不要放宽白名单。OCR 昵称不具备可信身份认证能力。

ReplyGenerator 默认轮换本地话术。GatewayContract 只描述二期服务端 POST /api/channel/inbound，channel 为 qianniu_desktop，policy 为 qianniu_cs，不携带密钥、不调用网关。观察专用 dry_run.sqlite 先原子占用两小时名额，再规划 3 至 8 秒延迟，不等待或执行动作。默认关闭时不采集。ForegroundInput.Dispatch 的干跑路径仅返回互斥锁名称供校验，不打开或争抢锁。

## B 工位只读探查

把本目录单独复制到 Windows 10 1703 以上或 Windows 11 本地目录，保留所有 C# 文件和脚本。使用已有 .NET Framework 4.8 和 Windows PowerShell。普通用户在千牛和企微所在的同一交互会话打开两个主窗，手动左右分屏、还原聊天窗，在该目录运行

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\probe.ps1
~~~

控制台显示每窗建议、抓屏状态、分屏摘要和本次新建的 %TEMP%\qianniu-<随机标识>.json。仅本次 PowerShell 进程使用 Bypass。可用 -OutputPath 指定不存在的新文件，脚本拒绝覆盖。临时编译的程序退出后删除。用 -SelfTest 只运行隔离自检，需要 SDK，无需打开千牛。

- processes 按已知进程名匹配，windows 枚举这些进程的可见顶层窗口及 WeWorkWindow，标题仅保留产品名。新版本进程改名可能漏检。pairs 按两侧各自的 index 对应交叠像素。贴边为 separate，缺窗、最小化或无效矩形不能确认安全。结果只代表枚举时刻，其他应用的遮挡、之后的移动和焦点仍需复核。
- uia 最多采样 400 个节点，按类型和 AutomationId 记录会话、未读、买家、消息、编辑框和发送按钮的候选信号，不获取 Name、Value 或聊天正文。六项齐全才建议 UIA 优先。limited 表示可能截断，timeout 或 unavailable 代表未确认。此只读探针不执行观察版红点或弹窗识别。
- printWindow 和 renderFullContent 分别对应 0 和 2。仅在内存对中央区域采样，超过 99% 近黑像素时标 black，非黑也可能是空白或过时画面。UIA 和两次截图各用独立子进程，单窗最多等待约 14 秒。不得据此自动启用发送。

## 后续接入约束

Guard18 的人工输入保护、StationDesktop 的窗口校验和 Worker 的前台检测应继续保留。现有 Polaris-Lab16-Desktop 是实例锁，不协调新模块。此次没有接入企微，现役进程不会自动参与互斥。

未来两端必须在同一登录会话各自的一次性辅助进程调用 ForegroundInput.RunInHelper，同步包住焦点复核和完整的一次输入，不得跨 await、派发后台输入或嵌套调用。Local\PolarisB_ForegroundInputLock 最多等待 400 ms，超时或接管废弃锁均放弃本轮。操作超 2500 ms 看门狗会终止整个辅助进程（退出码 124），由系统释放锁。严禁从常驻进程调用。超时后需重新核实现场，不能假定前次操作未生效。
