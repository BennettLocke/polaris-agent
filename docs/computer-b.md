# 北极星 · 电脑 B 安装与办公室联调

## 先准备电脑

- 推荐 Windows 11 x64、4 核处理器、8 GB 内存和 10 GB 可用硬盘。这是本机演练的建议值，使用在线 MiMo 不需要独立显卡。
- 安装 [Git for Windows](https://git-scm.com/download/win) 和 [Python](https://www.python.org/downloads/windows/) 3.14 x64，安装时使终端能运行 `python`。当前工程支持 3.12 至 3.14。准备 Edge 或 Chrome。
- B 用稳定的 Windows 普通用户运行。给 B 配置仓库只读权限。首次安装需要访问 Gitee 和 Python 软件源。A、B 在同一办公室内网，测试时接通电源并保持唤醒。建议在路由器为 B 保留地址。
- 暂时不用安装千牛、登录客户群、开放数据库或复制网站密钥。所有群聊都是演练数据。B 可以独立运行，只有远程查看才需要 SSH。

## 第一次安装

在 B 的 PowerShell 中执行。版本可按已确认的提交固定。代码与数据目录请分开。

```powershell
Set-Location $HOME
git clone https://gitee.com/b945582097/polaris-client.git
Set-Location polaris-client
git rev-parse HEAD
.\station.cmd doctor
.\station.cmd install
.\station.cmd start
```

先核对提交号。doctor 输出中 python_supported、git、port_free 应为 true。install 在独立目录准备当前 HEAD，验证模拟收发和重启后记录选中的版本。以后运行只需从仓库执行 `.\station.cmd start`。浏览器打开 [电脑 B 本机面板](http://127.0.0.1:8716/)，在左下方核对设备编号和提交号。默认不启动模型，不在后台常驻。保留运行终端，退出用 Ctrl+C 或从第二个终端执行 `.\station.cmd stop`，等待原窗口停止。

需要在 B 上做模型联调时，首次安装可选用 `.\station.cmd install --agent`。已经安装的版本不会就地重装。默认模型联调在开发机即可完成。安装后定时器、任务与模拟数据保存在 B，本地开发机断开不会影响已启动的 B 进程。

| 位置 | 用途 |
| --- | --- |
| `%LOCALAPPDATA%\Polaris\station\versions` | 每个完整提交号独立的源码和依赖 |
| `%LOCALAPPDATA%\Polaris\station\data` | B 的数据库、备份及可选 local-skills 包 |
| `%LOCALAPPDATA%\Polaris\station\active.json` | 当前和上一次选中的版本 |
| `%LOCALAPPDATA%\Polaris\station\operations.jsonl` | 本机维护操作、用户、时间和结果 |

调试另一套隔离数据时，对所有 station 命令一致追加 `--home "$env:LOCALAPPDATA\Polaris\debug" --port 8717`。不要把运行目录放进 Git，也不要共用数据库。

## 从 A 看 B

1. 经办公室管理员同意后，B 按 [微软 OpenSSH 指引](https://learn.microsoft.com/zh-cn/windows-server/administration/openssh/openssh_install_firstuse) 准备 OpenSSH Server 和独立维护账户，A 准备 OpenSSH Client。仅允许授权内网来源访问 SSH，建议使用密钥认证。只读查看使用受限的转发账户，勿向查看人员分配 B 的系统维护权限。不做公网端口映射。脚本不会修改防火墙、注册服务或自动配置登录。
2. 在 B 本机启动 `.\station.cmd start --secure`。按提示分别输入不同的操作员和只读访问码，每个至少 16 位非空白 ASCII 字符。仅在本次进程生效。已运行普通模式时先停机再启动。不要通过远程终端长期挂起主服务。
3. 在 A 的 PowerShell 执行下列命令。替换真实主机和账号，首次连接时对照 B 管理员提供的主机指纹。转发语法见 [OpenSSH 客户端手册](https://man.openbsd.org/ssh.1)。

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18716:127.0.0.1:8716 维护账号@电脑B的内网地址
```

打开 [从 A 访问 B](http://127.0.0.1:18716/)，用只读访问码登录，确认左下方是 B 的设备编号。A 自己的 8716 仍然独立。关闭隧道后 B 本机进程应继续运行。管理页面不需要在 B 的局域网地址直接开放 8716。

## 运行、备份、升级和回退

- 查看在线状态可执行 `.\station.cmd diagnose`，受控模式加 `--secure` 输入访问码。在线备份在运行诊断页。离线备份执行 `.\station.cmd backup`。快照必须和同名 JSON 校验文件一起保留。
- 先在 B 停止接收新演练，检查发送中和待核对任务。全局暂停会撤销旧预览和计时。保留待办的停机检查可用 Ctrl+C 正常退出。安装工具在服务在线时拒绝切换，在存在结果不确定的发送中任务时拒绝离线快照。
- 更新先记录 A 的 40 位提交号，替换命令中的示例。B 拉取仓库代码并按指定提交部署，仓库本身保持干净。只 fetch 代码不会改变 B 的运行版本。

```powershell
.\station.cmd update --commit <完整提交号>
.\station.cmd update --commit <完整提交号> --confirm
.\station.cmd check
.\station.cmd start --secure
```

安装器对停机数据库做备份，在副本上验证迁移和启动，在临时目录演练模拟收发。自检失败不会切换当前版本。成功后核对站点编号、任务和回执数。后续需要回到上一份标记成功的版本，停机后先执行 `.\station.cmd rollback` 查看目标，再执行 `.\station.cmd rollback --confirm` 和启动命令。没有可用旧版时不允许回退。旧版本不识别当前数据库时保留当前代码与数据，恢复副本到新目录并人工比对增量。禁止直接用旧备份覆盖现有数据库。v0.1.0 没有站点管理器，不支持直接切回它。

## 两台实机验收表

| 项目 | 操作 | 记录 |
| --- | --- | --- |
| A 版本交接 | A 与 B 对比提交号，B 重启后核对设置、计时与待办 | 待实机 |
| B 定位故障 | B 点击模拟库存超时，A 用只读账号按追踪号查询，导出诊断，确认不可操作 | 待实机 |
| C 断开重连 | B 设 1 分钟后点客户提问，A 关闭隧道并等待，再连 A 核对只生成一次 | 待实机 |
| D 故障回退 | 在独立测试目录演练候选失败和旧版切回，核对记录未少、未重发 | 待实机 |

只需要分享 B 的 Windows 版本、设备编号、可达内网地址和检查结果。不要分享密码、令牌、私钥或业务数据库。
