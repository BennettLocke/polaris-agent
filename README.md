# 北极星桌面智能体

v0.1.0 · 第一期本机演练版

面板只监听本机。使用虚构订单、模拟库存和模拟会话，所有确认只写入本机 SQLite 回执。没有注册企业微信、千牛、ERP 的真实收发工具。程序不会操作已登录的客户端。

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
4. 在技能中心修改新问题的等待分钟数，默认 5 分钟。打开每日缺货汇总，选择内部群和本机时间，保存后可模拟今日到点。每天最多一份，变更配置会撤销旧预览，支持回退上次汇总配置。
5. 全局暂停会撤销预览并清空等待中的问题。恢复后不补发。运行诊断提供最近 50 条记录、脱敏诊断和本机备份。

## 数据和另一台电脑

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

默认安装使用本地规则，跳过可选的 Parlant 测试。安装 agent 依赖可验证 Parlant 4 的代理、规则和库存工具注册接口。测试替换了服务端调用，没有请求模型。模型对话、消耗统计和生产权限核验留待联调。

| 位置 | 功能 |
| --- | --- |
| `polaris/engine.py` | LangGraph 校验、路由、执行、记录。以事件编号和业务版本防重。 |
| `polaris/store.py` 与 `actions.py` | SQLite 保存任务、计时、设置与回执。确认和写入回执分两步，中断时转待核对。 |
| `skills/*` 与 `polaris/tools.py` | 技能说明、版本、事件、处理器与工具白名单。仅加载声明，新增处理器需要代码和测试。 |
| `polaris/events.py` 与 `fixtures.py` | 演练输入约定和虚构样例。身份、真实提及及订单确认目前均来自样例。 |
| `polaris/parlant_policy.py` | 可选规则注册入口，只提供模拟库存查询。 |
| `polaris/web.py` 与 `static/` | 本机 API 和独立界面。定时按本机时间运行，错过的每日任务不自动追补。 |

当前超时演练按一个客户群中的单一待答问题合并追问。尚未实现多人话题识别、真实窗口回读、知识审核发布或实机跨电脑验收。
