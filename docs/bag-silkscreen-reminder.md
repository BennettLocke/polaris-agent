# 提袋丝印工单定时提醒

通知中心的「提袋丝印定时提醒」默认关闭，目标群为空。预览只读 ERP，不入队。保存正式群后，B 端须按本次绑定凭证核实群名，正式群试发还需要二次确认。工作群不参与客户群采集和值班回复。

## 配置

- 设置 `POLARIS_ERP_BASE_URL`，或通过 `POLARIS_ERP_BAG_SILKSCREEN_SUMMARY_URL` 指定完整地址。GET 路径为 `/api/workflow/orders/bag-silkscreen-reminder-summary`。沿用 `POLARIS_ERP_READ_TOKEN`，也可使用 `SJAGENT_AGENT_READ_TOKEN`。令牌只通过私有环境变量注入。
- 请求固定使用 `scope=bag_only`、时段 `slot` 和已保存的 `morning_time`。定时以 ERP 当前时间为准。预览及试发附上海本地 `as_of` 和同日 `date`。
- 沿用 UV 默认时间，傍晚 18:00、晚间 22:30、晨间 00:00。各档可改时间，支持工作日、停发日期及零单静音。按 `unmade_total` 计算命中数。晚间和晨间按接口顺序展示前 15 单，纯数字补「个」，已有中文单位或 PC、PCS 时保留单位。
- 调度宽限 30 分钟，拉取失败间隔 60 秒和 180 秒重试。队列空闲且 B 端在线并上报 `bagSilkscreenReminder=true` 时才入队。仅具备 UV 能力的客户端无法领取。
- 配置键为 `bag_reminder`，执行表为 `bag_reminder_runs`。正式与试发键分别以 `bag-silkscreen:`、`bag-silkscreen-test:` 开头。任务使用 `work_reminder.bag_silkscreen=true`，明细仅包含 `customer`、`color` 和带单位的 `qty`。服务端、客户端及 C# 粘贴校验都需升级。

## 离线验收

使用模拟数据运行 `pytest website/test_bag_reminder.py tests/test_desktop_reminder37.py tests/test_lab19.py`。通知中心浏览器检查使用 `python website/notify_smoke.py <本地前端构建目录>`。在 Windows 构建机仓库根目录运行 `python -B desktop/app/verify.py`，包含 C# 模板校验、双通道打包、自检及桌面回归。无需发布或连接真实工位。
