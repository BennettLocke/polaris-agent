# 北极星桌面智能体

**[进货对账与无人值守 v0.32–v0.33](docs/operations33.md)**　在「通知记录」查看进货对账和工位状态。「内部通知」可开关每天 09:00 的昨日进货日报。

**[通知中心与统一客户端 v0.31.0](docs/operations31.md)**　从[网站通知中心](https://ai.513sjbz.com/admin/polaris#purchase)或正式版北极星打开通知记录、进货管理、内部通知、群聊与值班、异常处理。进货群经 B 核实后仅处理新进货，原有绑定需手动替换才会变更。

Windows 上运行 `python -B desktop/app/build.py` 生成正式版和独立离线演练版，运行 `python -B desktop/app/verify.py` 验证。推送代码、签名发布、工位安装和实机验证分开执行。参见[统一桌面与回退](docs/desktop28.md)和[群聊发现](docs/lab251.md)。

**[北极星知识库 v0.21.1](docs/lab21.md)**　登录[网站后台 → 桌面智能体 → 知识库](https://ai.513sjbz.com/admin/polaris#knowledge)统一维护。A 的快捷方式打开同一页面。B 继续同步通过审核的知识库，当前进货版本不会向客户发送回答。

Windows 桌面端 v0.15.0 · 企业微信只读观察与智能回复预演　|　[远程调试中心](docs/debug-center.md)　|　[B 三群自动回复 v0.19.0](docs/lab19.md)　|　[只读预演](docs/lab18.md)　|　[历史收发联调](docs/lab17.md)

历史版本 Lab19 的自动回复功能已被进货试点替代。运行时不要再启动旧窗口。F10 可停止 B 的任务。Lab18 保留只读预演功能，两个版本不能同时启动。Lab17 的 38 至 46 号实发测试已完成，原发送账本保留。此入口与日常桌面应用互斥使用。此前记录见[单条发送测试](docs/wecom-send-test.md)和 [v0.16 稳定性测试](docs/lab16.md)。

B 电脑的[回复预演使用说明](docs/reply-previews.md)介绍了三个测试群、MiMo 和 ERP 的联调范围。勾选预演后会按需查询真实商品和库存，B 可选择向 A 的[远程调试中心](docs/debug-center.md)共享测试群预演详情。授权轮询会切群并可能将会话标为已读。日常桌面应用的只读观察不会在企业微信中输入或发送消息。

## v0.5.0 后台、网站设置与模拟演练

网站管理员在「桌面智能体 → 版本管理」中确认切换。首次安装、验签、切换检查和恢复步骤见[更新手册](docs/updates.md)。网站「发布规则」只控制客服规则。

**日常使用请看 [桌面应用与网站管理](docs/desktop-and-cloud.md)。** [维护工具和办公室联调](docs/computer-b.md) 及 [v0.2.0 基线验证](docs/validation.md) 保留作历史参考。

- 模拟事件先写入 SQLite，再由 LangGraph 处理。临时读取异常最多尝试 3 次。每条任务可按追踪号查看来源、步骤、失败类别和回执。模型探针不进入发件箱。
- 技能中心可选观察、辅助和自动演练，默认辅助。自动仅限千牛问候白名单。暂停会取消旧预览，重置演练需先暂停并自动备份。
- 在运行目录的 local-skills 下复制 skills/internal_notify，修改目录名、同名 id、标题及内部模板，保留默认关闭。重启并启用后用模拟销售单测试。不得覆盖内置技能，不会执行上传的代码。
- 运行诊断可演练模拟库存超时和内外知识权限。每个快照务必保留同名 JSON 校验文件。旧版数据库首次升级前自动保存快照。

## 可选的 MiMo 单次联调

开发机安装 agent 依赖后，在当前进程安全配置 MIMO_API_KEY，运行 `.\.venv\Scripts\python.exe -m polaris.model`。也可以用 `--website-config <已授权的网站本地配置目录>` 只读加载现有配置。只允许指定 MiMo 入口和兼容模型，发送虚构输入。不要把配置文件或访问码放入 Git。

只有在进程中设置 POLARIS_MIMO_ENABLE=1 且配置 MIMO_API_KEY 后才展示付费测试按钮。每次手动点击产生一次模型请求。只读账号不能调用。测试环节使用独立的模拟话题，结果只在本地展示。面板的模型入口需安装 agent 依赖。

模拟面板只监听本机。使用虚构订单、模拟库存和模拟会话，所有确认只写入本机 SQLite 回执。该面板不操作已登录的客户端。员工桌面的企业微信观察与预演需要单独开启。

## 在 Windows 上启动

需要 Git 及 Python 3.12 至 3.14，本版验证使用 Python 3.14。首次安装需要联网获取依赖。安装脚本优先使用本目录或系统已有的 uv，否则用 pip 把 uv 安装到项目内的 `.tools`。

```powershell
git clone https://gitee.com/b945582097/polaris-client.git
Set-Location polaris-client
.\install.cmd
.\start.cmd
```

打开 [本机工作台](http://127.0.0.1:8716/)。关闭时在启动窗口按 Ctrl+C，或在同一项目下运行 `.\stop.cmd`。后续可双击 `start.cmd`。每次切换代码版本后重新执行安装命令同步依赖。

## 三分钟演练

1. 在工作台导入 S-018。点开甲厂可见山水红盒缺 50 套，每件 40 套，需补 2 件共 80 套，另有 10 个手提袋。乙厂只看到 10 个银色茶罐。点击重放，仍是两条任务。
2. 点击确认模拟发送，在任务记录核对回执。到技能中心解绑乙厂群，再新建演练，乙厂任务转人工。恢复绑定不会激活旧任务。
3. 点击客户提问，再点客户追问，保留首次截止时间。点员工已回会清除等待。再次提问并点模拟到期可直接查看建议。本人 @ 只模拟已验证身份，普通闲聊保持安静。千牛问候可以拟答，退款请求转人工。
4. 在技能中心修改新问题的等待分钟数，默认 5 分钟。打开每日缺货汇总，选择内部群和北京时间，保存后可模拟今日到点。自动触发为周一至周五，每天最多一份，变更配置会撤销旧预览，支持回退上次汇总配置。
5. 全局暂停会撤销预览并清空等待中的问题。恢复后不补发。运行诊断提供最近 50 条记录、脱敏诊断和本机备份。

## 开发机数据和隔离调试

默认数据位于 `%LOCALAPPDATA%\Polaris\simulation`。同一数据目录只允许一个服务实例。快照保存在该目录的 `backups` 中。不要把整个运行目录、访问码或备份放进仓库。

在电脑 A 用 `git rev-parse HEAD` 记录已验证的完整提交号。在电脑 B 使用单独的只读拉取权限克隆仓库，检出相同的版本，独立安装。首次运行核对左下角设备编号与版本。以下命令也可以在本机开一个独立调试实例。

```powershell
git switch --detach <已验证的提交号>
.\install.cmd
.\start.cmd --port 8717 --data-dir "$env:LOCALAPPDATA\Polaris\debug"
```

调试实例的停止命令为 `.\stop.cmd --data-dir "$env:LOCALAPPDATA\Polaris\debug"`。调试时只交换脱敏诊断文件。默认仅限本机使用，未配置访问码时本机用户能操作演练面板。启用受控访问可在启动进程的环境中配置独立随机访问码 `POLARIS_ADMIN_TOKEN` 和可选的 `POLARIS_VIEW_TOKEN`。只读账号不能执行操作。界面访问码只在当前页面内存中保存。跨机隧道、远程桌面和后台自启动尚未配置。

切换版本前暂停并备份。恢复时使用全新目录，保留原数据。恢复的实例处于暂停状态，旧预览转人工核对。先核对版本、任务数量和回执再恢复演练。

```powershell
$copy = Join-Path $env:LOCALAPPDATA "Polaris\restore-test"
.\.venv\Scripts\python.exe -m polaris --restore "<快照文件的完整路径>" --data-dir $copy
.\start.cmd --port 8718 --data-dir $copy
```

## 开发与验证

```powershell
.\install.cmd --extra agent
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check polaris tests
.\.venv\Scripts\ruff.exe format --check polaris tests
```

默认安装使用本地规则，跳过可选的 Parlant 测试。安装 agent 依赖可验证 Parlant 4 的代理、规则和库存工具注册接口。测试替换了服务端调用，没有请求模型。真实单次调用和用量见本版验证记录。

| 位置 | 功能 |
| --- | --- |
| `polaris/engine.py` | LangGraph 校验、路由、执行、记录。以事件编号和业务版本防重。 |
| `polaris/store.py` 与 `actions.py` | SQLite 保存任务、计时、设置与回执。确认和写入回执分两步，中断时转待核对。 |
| `skills/*` 与 `polaris/tools.py` | 技能说明、版本、事件、处理器与工具白名单。仅加载声明，内部通知可用模板扩展，新增处理器需要代码和测试。 |
| `polaris/events.py` 与 `fixtures.py` | 演练输入约定和虚构样例。身份、真实提及及订单确认目前均来自样例。 |
| `polaris/parlant_policy.py` | 可选规则注册入口，只提供模拟库存查询。 |
| `polaris/web.py` 与 `static/` | 本机 API 和独立界面。定时按北京时间运行，错过的每日任务不自动追补。 |

当前超时演练按一个客户群中的单一待答问题合并追问。尚未实现多人话题识别、真实窗口回读、知识审核发布或实机跨电脑验收。

- [v0.34–v0.35 · 进货统计和白天观察](docs/operations35.md)
