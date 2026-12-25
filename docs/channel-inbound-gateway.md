# 统一通道网关对接说明（桌面端管理员 @ 北极星问答）

本模块落地「一脑多口」第一阶段：在企微测试群（及后台显式勾选的已核实客户群）中，当**全局内部人员/管理员名单（`globalStaff`）**内的成员明确 `@北极星` 提问（查库存/查工单/查单）时，由桌面端上报网站服务端（`polaris-console`），经服务端核验后固定以 `channel="wecom_desktop"`、`policy="external_admin"` 调用北极星统一通道网关 `POST /api/channel/inbound`，并经既有发送队列原路回发。

## 一、安全边界与防误扰原则

1. **铁壁权限判定**：
   - `channel` 固定为 `"wecom_desktop"`，`policy` 固定为 `"external_admin"`，均由网站服务端硬编码下发。
   - `/api/polaris-agent/purchase` 的 `op="channel38"` 严格白名单校验请求键集合，**绝不接受任何外部/客户端传入的 `policy` 或 `channel` 字段**。
   - 仅当发送者昵称（经 `insights.name_key` 规范化）命中全局内部人员名单（`insights.staff(db)`）时才放行；外部客户与非管理员严格拒绝，绝不调用 `/api/channel/inbound`。
2. **默认试点范围与群隔离**：
   - 默认开关 `enabled=true`，默认允许群范围 `rooms=[1]`（**仅「北极星测试群」**），默认触发昵称 `bot_names=["北极星", "北极星AI"]`（同时识别并清洗企微自动补全格式 `@北极星AI(北极星AI)`）。
   - 后台「通知中心 → 群聊与值班 → 管理员 @ 北极星问答」提供总开关、测试群/已核实客户群勾选、以及触发 `@` 昵称配置。
   - 严格禁止勾选与触发 `进货群`、`工作群`（UV 制作群）、`内部群` 与 `北极星通知中心`（room 4）；既有进货通知、UV 定时工单提醒、夜间值班与白天客户群学习规则零破坏。
3. **防自触发、防死循环与本地脱敏诊断**：
   - 桌面端仅采样 `INBOUND` + `TEXT` + 高置信标签（`source="label"`, `score>=0.88`）气泡，严格忽略 `OUTBOUND` 自身回复，且需两帧稳定确认；`readState="gap"` 后只要尾气泡不在启动基线及已处理集合中且通过全部安全核验，可在下一稳定帧恢复上报。
   - 桌面端将尾气泡状态变迁、拒判原因与上报结果以脱敏 JSONL 追加写入 `Lab19\run\channel38.jsonl`（同一 `tail_token` + 同一拒判原因不重复刷屏，绝不落盘任何密钥或聊天正文）。
   - 服务端额外拦截 `本机人工` 及配置中的机器人自身昵称；回复文本入队前剥离 `@` 与 `＠`。
   - 桌面端本地缓存最近 256 个已上报 `token`；服务端通过 `channel_inbound_runs.id` 主键幂等 + 60 秒内 `(room, sender_id, content_hash)` 去重防 OCR 抖动重发。
   - 白天学习（`insights35.receive`）自动识别近期机器人通道回复并记为 `gap`，不污染客户问答学习。
4. **策略拒绝与异常优雅降级**：
   - 网关返回 HTTP 200 + `denied: true` 时，直接清洗并原路回发 `reply`，**严禁换策略重试**。
   - 网关调用严格在 SQLite 写锁外异步执行；遇到超时、401/403、503、网络不可达或非法 JSON 时，仅记录服务端安全精简日志与 `gateway_failed` 状态，**绝不向群内输出报错堆栈或密钥信息**。
5. **不阻塞高优进货通知**：
   - `channel_reply` 任务优先级为 `8`，且 `poll` SQL 将 `report33`、`work_reminder`、`channel_reply` 统一排在进货/内部/值班通知之后；仅向已上报 `channel38=true` 能力位的新版 B 端下发。

## 二、环境变量（零新增密钥，直接复用现有配置）

| 变量名 | 说明 | 优先级 / 默认值 |
| --- | --- | --- |
| `POLARIS_CHANNEL_INBOUND_URL` | 可选，完整网关地址覆写 | 最高 |
| `POLARIS_ERP_BASE_URL` | 复用现有 ERP 基址，自动拼接 `/api/channel/inbound` | 次之 |
| `POLARIS_ERP_UV_SUMMARY_URL` | 若仅配置了 UV 汇总完整 URL，自动提取协议与主机拼接 `/api/channel/inbound` | 再次 |
| 默认基址 | 同机同端口默认地址 | `http://127.0.0.1:8080/api/channel/inbound` |
| `POLARIS_ERP_READ_TOKEN` | 复用现有 ERP 只读鉴权密钥，通过 `X-SJ-Agent-Token` 传递 | 优先 |
| `SJAGENT_AGENT_READ_TOKEN` | 兼容别名兜底 | 兜底 |
