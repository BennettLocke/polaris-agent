# 千牛待打印快递清单 · 通知中心接入

默认不转发、不定时、不发送异常提醒、未绑定群。页面入口为 `/admin/polaris#qianniu-print` 或 `/admin/purchase#qianniu-print`。本功能仅发送企微工作提醒，不读群回复，不执行打印或发货。既有千牛转接提醒仍锁定在 4 号内部群，两者分开。

## 给 ERP 后台的 HTTP 契约

沿用通知中心同源 `/api/polaris/purchase`，GET 和 POST 都要求有管理权限的 `session` Cookie。POST 另需 `Origin: https://ai.513sjbz.com`、`X-Polaris-Admin: 1`、`Content-Type: application/json`，请求体最多 8192 字节。以下为本页用到的完整字段。管理操作成功返回 HTTP 200，业务校验失败 400 `{error:string}`，基础校验错误 400、管理会话或来源不符 403 返回 `{error:number}`。超限 413。不要把 B 机密钥交给管理前端。

| 请求 | JSON 请求体 | 响应 |
|---|---|---|
| GET | 无，无需 view 参数 | 既有通知中心状态加 `qianniuPrintReminder: State`，读取 `device.qianniuPrintReminder` 能力、`device.online_status`、`paused`、`rooms[].name` |
| POST 保存 | `{op:"qianniuPrintSave", ...Config}`，平铺全部字段 | `{ok:true,qianniuPrintReminder:State}`，revision 增 1 |
| POST 预览 | `{op:"qianniuPrintPreview", is_test?:boolean}`，默认 false | `{ok:true,preview_text:string,is_stale:boolean,warning:boolean}`，实时渲染已保存设置，不入队 |
| POST 试发 | `{op:"qianniuPrintTest",revision:number,confirmFormal?:boolean}` | `{ok:true,job_id:string,qianniuPrintReminder:State}`，仅确认入队，跟踪 runs 的状态 |

```ts
type Config = {
  revision:number; enabled:boolean; target_group:string; time:string;
  stale_minutes:number; send_warnings:boolean; note:string;
}
type State = {
  config:Config; groups:string[]; snapshot:(Snapshot & {received_at:number})|null;
  is_stale:boolean; warning:boolean; state:Snapshot["state"]|"missing";
  preview_text:string; runs:Run[];
}
type Run = {
  id:string; job_id:string|null; target_group:string; is_test:0|1;
  status:string; error:string; created_at:number; updated_at:number;
  preview_text:string; revision:number;
}
type Snapshot = {
  captured_at:number; page:number; count:number;
  state:"visible"|"complete"|"hidden"|"loading"|"empty"|"incomplete"|"login"|
        "qr"|"slider"|"captcha"|"error"|"conflict"|"stale";
  rows:Array<{code:string;sku:string;qty:number;
              printing:"unprinted"|"partial"|"issued"|"unknown"}>;
}
```

- 保存示例为 `{"op":"qianniuPrintSave","revision":0,"enabled":false,"target_group":"北极星测试群","time":"17:00","stale_minutes":20,"send_warnings":false,"note":""}`。初始 target_group 为空。revision 必须匹配 GET 的值，冲突时刷新。每日一个北京时间 HH:mm，阈值为 5 至 30 的整数，附言限 0 至 24 个汉字及「，。！、」，仅供管理人员填写通用提示，禁止填入个人资料。
- 群名取自 groups，含已启用且可写的固定测试群、已由 B 核实且不值班的现有工作群。禁止新建任意群绑定。关闭定时可清空目标。试发前请显示目标群和预览，正式工作群须明确二次确认并传 confirmFormal=true。默认不允许试发警示文本。当前三表实单需要先打开 send_warnings，仍保持 enabled=false。
- 每 60 秒最多成功提交一次试发。B 必须 22 秒内上报新能力，队列须未暂停且未在联调。关闭或改配置会取消未领取任务，在途任务存在时拒绝修改。最近 10 次 runs 按插入倒序，status 沿用 jobs（queued、reserved、submitted、confirmed、review、verified、unsent、cancelled、expired、lookup_failed 等），另有 skipped，原因见 error。审计写入 trace，配置及最新快照存于原 SQLite config，运行表为 qianniu_print_runs。
- 调度由 assurance33 每约 20 秒内部检查，未开放远程强制触发接口。仅 enabled 且当前分钟命中时创建 `qn-YYYYMMDD-HHmm` 唯一记录，跨进程由 BEGIN IMMEDIATE 和主键去重。遇到异常发送关闭、离线、暂停、目标失效会记 skipped，本时段不补发。服务整分钟停机不会追补。任务有效期 5 分钟，优先级 9；领取和提交授权前再核实版本、目标、内容、快照和时效。变化时阻止旧消息并转人工核对。

## B 机上报

`POST /api/polaris-agent/purchase` 沿用站点 Bearer（48 位字母数字、下划线或短横线）及 JSON、8 KiB 限制。station 与凭据匹配，设备未撤销、未暂停、桌面在线、90 秒内心跳且规则已应用。示例只展示结构，时间须来自 Edge 本次 DOM 读取。

```json
{"op":"qianniuSnapshot","worker":"0.25.1","station":"ec2b1005","snapshot":{"state":"visible","captured_at":1798516802000,"page":1,"count":1,"rows":[{"code":"B001","sku":"喜悦 半斤-卡其色","qty":1,"printing":"unprinted"}]}}
```

200 返回 `{ok:true,received_at:number}`。认证失败 401，设备条件不符 403，外层结构错误 400，快照校验或倒序冲突 409 `{ok:false}`。上报不修改设备心跳、不入队。B 执行器沿用 poll 协商 `qianniuPrintReminder:true`，只给支持此能力的客户端下发 `work_reminder.qianniu_print`。

- captured_at 是 Unix 毫秒，其余时间戳用 Unix 秒。received_at 记 114 首次接收该采集的时间。相同内容重试不会续期，同一时间仅允许降级为 stale。过期按采集时间判断，到阈值或跨北京时间自然日失效。state 为有效判定，snapshot 为最近上报，展示消息使用 preview_text。缺失时 is_stale 也为 true，除 complete 外 warning 均为 true。页面关闭或冻结可能没有最后一个事件，等待阈值兜底。DOM 采集时间不能证明平台后台已刷新。
- visible 和 complete 要求 page、count 为 1 至 100 的整数。count 是可见订单去重数，含已打项，不等于包裹或待打数。匿名码 B001 至 B100 仅在当次有效，qty 为 1 至 999，0 表示待核。最多 15 行，已打印跳过。安全规格按原文显示，无需逐款登记。完整单页须页码、总数、行数、包裹归属、待发状态、发货期限、未打未取号和规格数量均可验证。三表模式只发 visible。其余状态 page=count=0、rows=[]，不接收任意备注、页面内容或额外字段。
- sku 仅来自商品或规格列，保留“坑涧肉桂-SJ00900;100个;55MM×150MM”“喜悦 半斤-卡其色”“纯色泡袋 170mm × 2”等原文。扩展将普通、全角及不换行空格合并为一个空格，保留中英文、数字及常用规格标点，最多 80 字。空值、超长、控制字符、链接、疑似姓名、收件和地址特征、连续 7 位数字或标点隔开的 10 位以上数字降级为 unknown，群内显示“规格待核”。不截断后放行。短中文词可能误判，商品列内无标签的个人信息也可能无法由规则完全识别，试发前须核对预览。
- 上报使用紧凑 UTF-8 JSON，15 行各 80 个汉字仍在原 8 KiB 限制内。伪造不合规规格的请求整份拒收。B 端按结构重渲染并独立校验行号、规格、购买数量和打印后缀，规格中的乘号不会改变购买数量。千牛清单最多 1800 字，UV 和提袋仍限 1200 字。
- 环回端校验来源、配对码和原快照结构，重建匿名对象，再次校验后发送，服务端独立严格校验。上报线程只保留最新一份，变化或 120 秒心跳触发，失败从 5 秒指数退避至 300 秒，无磁盘积压、无重定向。旧版或演练页无真实时间戳，启用上报后拒收。隐藏页面只发隐藏状态。登录或验证锁定后需人工核实并重新配对。

## 离线预览实际输出

已核实单页合成样例

```text
【今日待打印快递清单】
已核实待打印 1 笔
B001 坑涧肉桂-SJ00900;100个;55MM×150MM × 1（快递单未打）
上次更新：2026-12-29 12:00
```

真实三表结构的保守口径

```text
【今日待打印快递清单】
清单不全，第 1 页可见 1 笔，分页总数待核对
仅列待打及待核项，最多 15 行
B001 坑涧肉桂-SJ00900;100个;55MM×150MM × 1（快递单未打）
上次更新：2026-12-29 12:00
请人工核对千牛页面
```

过期和拦截

```text
【今日待打印快递清单】
数据已过期，请检查页面是否休眠或已关闭
上次更新：2026-12-29 12:00
请人工核对千牛页面
```

```text
【今日待打印快递清单】
千牛滑块验证拦截，已停读
上次更新：2026-12-29 12:20
请人工核对千牛页面
```

## 获准后分阶段上线与回滚

1. 先备份 114 的服务、管理静态资源和队列库。一起部署 website 服务模块及同版 desktop/lab22/contract22.py，重启 polaris-console，更新管理页面。无需修改 nginx 或新增密钥。确认未绑定、定时与异常发送均关闭。
2. 获准后在 B 独立目录更新扩展 1.1.0、receiver.py、uplink.py，重新加载并配对。先用无上报参数的本地模式验证，再用原站点受限密钥文件启动。不得将密钥复制到扩展或写入命令行。示例为 `python -B receiver.py <扩展ID> --uplink-url https://ai.513sjbz.com/api/polaris-agent/purchase --token-file <既有preview.key路径> --stale-minutes 20`。两端阈值保持一致，较短阈值优先。重启时重新配对。此时仅检查 GET 和预览。
3. 试发前另行批准并发布含 flow22、contract22 和 PurchaseFormat 的同版 B 客户端。旧版 C# 的工作提醒白名单只允许 UV 和提袋，须更新后才能通过粘贴校验。确认能力位、队列状态及目标，先选测试群，保持定时关闭，人工确认后才试发一次。正式群与定时另行授权。
4. 回滚先关闭定时、清空目标并保存，核对在途或待复核任务，已授权发送无法撤回。停止接收端，恢复旧扩展与本机配对，先回退 B 客户端再回退 114 和静态资源。新增表可保留，不覆盖回滚期间其他队列数据。
