# 千牛首响准备

本目录独立于常驻客户端。没有发送器、键鼠操作、网络请求或安装步骤。勿把报告、账本或白名单提交到仓库。

## B 工位只读探查

把本目录单独复制到 Windows 10 1703 以上或 Windows 11 本地目录，保留三个 C# 文件和脚本。使用已有 .NET Framework 4.8 和 Windows PowerShell。普通用户在千牛和企微所在的同一交互会话打开两个主窗，手动左右分屏、还原聊天窗，在该目录运行

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\probe.ps1
~~~

控制台显示每窗建议、抓屏状态、分屏摘要和本次新建的 %TEMP%\qianniu-<随机标识>.json。仅本次 PowerShell 进程使用 Bypass。可用 -OutputPath 指定不存在的新文件，脚本拒绝覆盖。临时编译的程序退出后删除。用 -SelfTest 只运行隔离自检，无需打开千牛。

- processes 按已知进程名匹配，windows 枚举这些进程的可见顶层窗口及 WeWorkWindow，标题仅保留产品名。新版本进程改名可能漏检。pairs 按两侧各自的 index 对应交叠像素。贴边为 separate，缺窗、最小化或无效矩形不能确认安全。结果只代表枚举时刻，其他应用的遮挡、之后的移动和焦点仍需复核。
- uia 最多采样 400 个节点，按类型和 AutomationId 记录会话、未读、买家、消息、编辑框和发送按钮的候选信号，不获取 Name、Value 或聊天正文。六项齐全才建议 UIA 优先。limited 表示可能截断，timeout 或 unavailable 代表未确认。视觉兜底仅是路线建议，尚未识别红点或安全弹窗。
- printWindow 和 renderFullContent 分别对应 0 和 2。仅在内存对中央区域采样，超过 99% 近黑像素时标 black，非黑也可能是空白或过时画面。UIA 和两次截图各用独立子进程，单窗最多等待约 14 秒。不得据此自动启用发送。

## 后续接入约束

Guard18 的人工输入保护、StationDesktop 的窗口校验和 Worker 的前台检测应继续保留。现有 Polaris-Lab16-Desktop 是实例锁，不协调新模块。此次没有接入企微，现役进程不会自动参与互斥。

未来两端必须在同一登录会话各自的一次性辅助进程调用 ForegroundInput.RunInHelper，同步包住焦点复核和完整的一次输入，不得跨 await、派发后台输入或嵌套调用。Local\PolarisB_ForegroundInputLock 最多等待 400 ms，超时或接管废弃锁均放弃本轮。操作超 2500 ms 看门狗会终止整个辅助进程（退出码 124），由系统释放锁。严禁从常驻进程调用。超时后需重新核实现场，不能假定前次操作未生效。

safety.py 使用标准库。由单一事件循环持有 FirstReply(Config(), Ledger(path))，默认关闭且仅观察。path 应位于用户私有的本地可写目录，使用同一店铺稳定买家 ID 和同一账本。小号测试时设置非空 allow_buyers 元组，空集合不限制买家。plan 返回轮换话术和单调时钟到期时间，等待期间不持锁。到期后重新核验当前会话，调用 reserve，默认 dry_run 不写账本。真实预占以 SQLite 事务清理过期项并写入买家 ID 摘要，预占后即使结果不明也保留两小时，不自动重试。

外部检测器需将 slider、security_popup、offline、error、ok 事件传给 observe。前三种立即熔断，连续三次 error 同样熔断，ok 仅清零未熔断时的计数。回调接收无买家信息的告警字典，未连接飞书。熔断仅在当前实例内保持，人工核查后才应重建实例。
