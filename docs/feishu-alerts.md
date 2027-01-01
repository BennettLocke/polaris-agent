# 北极星离线与发送告警（飞书三级升级）配置与联调

告警完全由网站后台（`website/feishu_alert.py`）发出，不依赖 B 机企微。输入框异常由客户端上报轻量
`editorEvent`（`id / room / tag / eventId / kind / phase / since / attempt`），**不上传草稿正文或任何聊天内容**。

## 一、触发与升级规则

以下情况在下一轮调度立即发 L1 卡片，后续沿用 15 分钟和 30 分钟升级。每单只建立一个告警周期。

- 已授权任务进入 `review`。网站保留授权记录，迟到回执只记审计，由人工核对后结单。B 端持久化任务编号，只有收到同单隔离确认、企微仍在前台、群名和输入焦点正常、布局掩码为 15 且无残稿，才继续处理下一单。
- 正式工作提醒定位终结。仅未进入编辑器、未授权、绑定和配置未变且有效期充足的任务可以在 30、45、60 秒后重搜。旧版客户端上报同名冲突时立即终结。试发不占用正式重搜次数。
- 进货日报在配置、绑定和有效期仍满足要求时，分别等待 45 秒和 120 秒重搜。最终定位失败单独触发飞书告警。
- B 工位上报保护停机。相同停机期间的重复心跳不会重复建单，正常心跳恢复后关闭。

其余情况按下表处理。

- B 工位离线从最后一次有效轮询心跳计算。网站每轮独立检查 `config.device.at`，超过 90 秒建立周期，下一次轮询自动关闭。没有历史心跳时不推送。
- 领取后 90 秒仍未获得提交授权的任务从转入 `review` 开始计时。按任务去重，人工核实、已处理或结单后关闭。已有进行中的编辑器告警时沿用该周期。
- 编辑器异常从首次受阻开始计时。原有退避和处理规则见下文。

| 时间（自各自的 `since` 起） | 动作 |
| --- | --- |
| 0 ~ 5 分钟 | 等待恢复。编辑器纯空白自愈成功只记 `INFO editor healed` 审计；短暂占用按 5s→10s→15s→30s 退避复查，不推手机 |
| 满 5 分钟（L1） | 发送红头飞书私聊卡片（`POST /open-apis/im/v1/messages`），保存 `message_id` |
| 满 15 分钟（L2） | 对 L1 消息调用短信加急（`PATCH /open-apis/im/v1/messages/:message_id/urgent_sms`） |
| 满 30 分钟（L3） | 再发一条升级私聊卡片，并对该消息短信加急，随后封顶停催 |

两次加急均先尝试短信。仅当飞书明确返回 230024（短信额度耗尽），立即对同一条消息调用应用内加急（`PATCH /open-apis/im/v1/messages/:message_id/urgent_app`）。应用内加急受理后正常推进，下一次加急仍优先发短信。两种渠道共用该步骤的重试次数，响应不明时暂停。已暂停的历史告警不会自动重放。

- 编辑器聚合去重：每个任务一个故障周期（`editor36` 表，按 `站点 + 任务 + since` 生成飞书 `uuid`），重复事件不重复推送。
- 自动止停：客户端恢复取单（`take`）、任务进入 `confirmed / verified / cancelled / unsent / expired`、
  网站点「已处理」「已人工发送」或在核对页确认后，立即关闭周期，后续升级全部取消。
- 排队任务占用最长 10 分钟且不越过 `until - 25s`，耗尽后转 `review` 人工核对。

离线和超时任务保存在 `feishu_incidents`，编辑器继续使用 `editor36`。`fault232.alert` 仅关联企微提醒任务。飞书各次请求的结果记录在 `feishu_attempts`，可在只读数据库中查看以下字段。

```sql
SELECT datetime(at,'unixepoch','localtime'), source, step, attempt, status, reason
FROM feishu_attempts ORDER BY rowid DESC LIMIT 50;
```

步骤 0、1、2、3 依次对应首次卡片、首次加急、升级卡片、再次加急。`accepted` 表示接口受理，无法证明手机已收到。明确拒绝记 `failed`，60 秒和 180 秒后各重试一次。连续三次失败后该周期停在当前步骤（`retry=-1`），需人工排查。短信接口没有幂等键，丢失响应或发送中断时记 `unknown` 并暂停，避免重复扣费。请在飞书应用后台核对调用记录、机器人权限、收件人范围和短信额度。恢复或处理后关闭周期。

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
- `im:message.urgent:app`（应用内加急，对应 `urgent_app`）
- `contact:user.id:readonly`（仅使用 `FEISHU_ALERT_MOBILE` 解析时需要）

并确保接收人在应用可用范围内、已与机器人建立会话（应用已启用机器人能力）。

## 四、联调验证

1. 本地离线合约测试（mock 网络，不发送任何真实消息）：

   ```powershell
   cd website; python -m pytest -q test_editor36.py test_feishu_incidents.py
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
