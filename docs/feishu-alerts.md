# 进货通知输入框告警（飞书三级升级）配置与联调

告警完全由网站后台（`website/feishu_alert.py`）发出，不依赖 B 机企微。客户端只上报轻量
`editorEvent`（`id / room / tag / eventId / kind / phase / since / attempt`），**不上传草稿正文或任何聊天内容**。

## 一、触发与升级规则

| 时间（自首次占用 `since` 起） | 动作 |
| --- | --- |
| 0 ~ 5 分钟 | 纯空白自愈成功只记 `INFO editor healed` 审计；短暂占用按 15s→30s→60s→120s 退避复查，不推手机 |
| 满 5 分钟（L1） | 发送红头飞书私聊卡片（`POST /open-apis/im/v1/messages`），保存 `message_id` |
| 满 15 分钟（L2） | 对 L1 消息调用短信加急（`PATCH /open-apis/im/v1/messages/:message_id/urgent_sms`） |
| 满 30 分钟（L3） | 再发一条升级私聊卡片，并对该消息短信加急，随后封顶停催 |

- 聚合去重：每个任务一个故障周期（`editor36` 表，按 `站点 + 任务 + since` 生成飞书 `uuid`），重复事件不重复推送。
- 自动止停：客户端恢复取单（`take`）、任务进入 `confirmed / verified / cancelled / unsent / expired`、
  网站点「已处理」「已人工发送」或在核对页确认后，立即关闭周期，后续升级全部取消。
- 排队任务占用最长 10 分钟且不越过 `until - 25s`，耗尽后转 `review` 人工核对。

## 二、环境变量（仅通过服务器私有配置注入，严禁写入仓库）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `FEISHU_ALERT_ENABLED` | 是 | 设为 `1` 才启动后台调度，其余值一律不发送 |
| `FEISHU_ALERT_APP_ID` | 是 | 独立飞书告警自建应用 App ID |
| `FEISHU_ALERT_APP_SECRET` | 是 | 对应 App Secret |
| `FEISHU_ALERT_RECEIVE_ID` | 二选一 | 接收人 ID |
| `FEISHU_ALERT_RECEIVE_ID_TYPE` | 否 | `open_id`（默认）/ `user_id` / `union_id` |
| `FEISHU_ALERT_MOBILE` | 二选一 | 未配置 `RECEIVE_ID` 时，用 `contact/v3/users/batch_get_id` 解析并缓存 `open_id` |
| `FEISHU_ALERT_SITE_URL` | 是 | 卡片「打开网站处理」按钮链接，必须 `https://` |

建议写入 systemd 的 `EnvironmentFile=`（权限 `600`，属主为服务账号），例如 `/etc/polaris/feishu-alert.env`：

```ini
FEISHU_ALERT_ENABLED=1
FEISHU_ALERT_APP_ID=<在飞书开放平台复制>
FEISHU_ALERT_APP_SECRET=<在飞书开放平台复制>
FEISHU_ALERT_RECEIVE_ID_TYPE=open_id
FEISHU_ALERT_RECEIVE_ID=<老板 open_id，或留空改填 FEISHU_ALERT_MOBILE>
FEISHU_ALERT_SITE_URL=https://<网站域名>/<进货通知页>
```

## 三、飞书应用权限

在开放平台为该自建应用开通并发布版本：

- `im:message`（以应用身份发消息）
- `im:message.urgent:sms`（短信加急）
- `contact:user.id:readonly`（仅使用 `FEISHU_ALERT_MOBILE` 解析时需要）

并确保接收人在应用可用范围内、已与机器人建立会话（应用已启用机器人能力）。

## 四、联调验证

1. 本地离线合约测试（mock 网络，不发送任何真实消息）：

   ```powershell
   cd website; python -m pytest -q test_editor36.py
   ```

2. 服务器单条测试卡片（只发一张联调卡片，**不触发短信加急**）：

   ```bash
   cd /path/to/website
   set -a; . /etc/polaris/feishu-alert.env; set +a
   python feishu_alert.py --test-card
   # 输出“测试卡片已受理”即凭据、权限、收件人均正常
   ```

3. 重启网站服务后，日志中若出现 `告警调度异常 <异常类型>`，按异常类型检查凭据、权限或网络；日志不会打印密钥。

> 短信加急会产生费用并直接打扰接收人，请勿在联调中人为制造 15 分钟以上的故障周期。
