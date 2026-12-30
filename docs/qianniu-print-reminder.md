# 千牛待打印快递清单 · 通知中心接入

默认不转发、不定时、不发送异常提醒、未绑定群。页面入口为 `/admin/polaris#qianniu-print` 或 `/admin/purchase#qianniu-print`。本功能仅发送企微工作提醒，不读群回复，不执行打印或发货。既有千牛转接提醒仍锁定在 4 号内部群，两者分开。

## 给 ERP 后台的 HTTP 契约

沿用通知中心同源 `/api/polaris/purchase`，GET 和 POST 都要求有管理权限的 `session` Cookie。POST 另需 `Origin: https://ai.513sjbz.com`、`X-Polaris-Admin: 1`、`Content-Type: application/json`，请求体最多 8192 字节。以下为本页用到的完整字段。管理操作成功返回 HTTP 200，业务校验失败 400 `{error:string}`，基础校验错误 400、管理会话或来源不符 403 返回 `{error:number}`。超限 413。不要把 B 机密钥交给管理前端。

| 请求 | JSON 请求体 | 响应 |
|---|---|---|
| GET | 无，无需 view 参数 | 既有通知中心状态加 `qianniuPrintReminder: State`，读取 `device.qianniuPrintReminder` 能力、`device.online_status`、`paused`、`rooms[].name` |
| POST 保存 | `{op:"qianniuPrintSave", ...Config}`，平铺全部字段 | `{ok:true,qianniuPrintReminder:State}`，revision 增 1 |
| POST 预览 | `{op:"qianniuPrintPreview", is_test?:boolean}`，默认 false | `{ok:true,preview_text:string,is_stale:boolean,warning:boolean}`，实时渲染已保存设置，不入队 |
| POST 试发 | `{op:"qianniuPrintTest",revision:number,confirmFormal?:boolean}` | `{ok:true,job_id:string|null,nothing_to_print?:boolean,qianniuPrintReminder:State}`，仅确认入队，跟踪 runs 的状态 |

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
- 群名取自 groups，含已启用且可写的固定测试群、已由 B 核实且不值班的现有工作群。禁止新建任意群绑定。关闭定时可清空目标。试发仅允许「北极星测试群」。保留 confirmFormal 布尔参数，任何值均不能放行其他群。默认不允许试发警示文本。当前三表实单需要先打开 send_warnings，仍保持 enabled=false。
- 每次请求刷新后冷却 60 秒，失败同样冷却。另保留成功入队间隔 60 秒。B 必须 22 秒内上报新能力，队列须未暂停且未在联调。关闭或改配置会取消未领取任务，在途任务存在时拒绝修改。最近 10 次 runs 按插入倒序，status 沿用 jobs（queued、reserved、submitted、confirmed、review、verified、unsent、cancelled、expired、lookup_failed 等），另有 skipped，原因见 error。审计写入 trace，配置及最新快照存于原 SQLite config，运行表为 qianniu_print_runs。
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
- 环回端校验来源、配对码和原快照结构，重建匿名对象，再次校验后发送，服务端独立严格校验。上报线程只保留最新一份，变化或 120 秒心跳触发，失败从 5 秒指数退避至 300 秒，无磁盘积压、无重定向。旧版或演练页无真实时间戳，启用上报后拒收。普通隐藏页面只发隐藏状态，按需刷新期间允许新文档读表。登录或验证锁定后需人工核实并重新配对。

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

## 1.2.0 试发前刷新协议

- 管理请求仍为 qianniuPrintTest。服务端在 SQLite config 记录唯一 refresh_nonce 和 Unix 毫秒 requested_at，提交后释放写锁，等候最多 28 秒。设备通过原鉴权入口 qianniuRefresh 携带 result=null 领取一次，空闲时返回 ok，领取后返回 command。无指令时仅查询邮箱，禁止触发订单页请求。设备结果走同一入口，result 只含 command、state，成功时另含 snapshot 和 B 机毫秒时间 claimed_at、reported_at。普通 qianniuSnapshot 不能完成请求。
- 扩展通过原 Origin、配对码和 127.0.0.1:18716 的 POST /refresh 向桥请求指令。桥只向固定 HTTPS 入口发起出站请求。后台保存冷却时刻和本次标签，按需调用一次 chrome.tabs.reload。新文档须在指令发起后创建，匹配标签、导航类型和 documentId。discarded 标签允许恢复导航。页面加载完成且 DOM 静稳后间隔 750 毫秒再读，比对一致才返回。后台计时器受限、浏览器休眠、丢包或时钟不同步都可能导致超时，无重刷和旧快照回退。
- 桥仅对本次新会话重建 Batch，保留验证锁。服务端独立检查已领取、未过期、command 全匹配、stable。B 机要求 claimed_at < captured_at ≤ reported_at < claimed_at + 28000，扩展按本地 started 计时。114 独立按 requested_at 限时 28 秒，复核 B 机时间顺序，采集和回报与接收时刻偏差均不得超过 120 秒。按接收时刻减去 B 机采集至回报的耗时换算，最早为 requested_at + 1。普通上报保持原字段，未来偏差不超过 120 秒时钳至接收时刻，按原始采集时间去重，重放不续期。入队前再核快照、配置和工位，原领取及提交复核照常执行。登录、安全验证、结构异常和标签歧义均终止。普通空表不能算 0，只有新文档空态行和分页明确共 0 条才允许 complete、page=1、count=0、rows=[]，响应 nothing_to_print=true、job_id=null，不入队。三表 visible 仍须允许不全提醒，空明细不发。当前页面重载不证明淘宝后端已同步，无法核齐分页时不宣称全店总数。
- 前端同步点见本仓 website/PurchasePage.tsx。旧版 request 的 12 秒超时短于服务端窗口，断开后服务端仍可能完成入队。旧按钮也会被历史告警禁用，确认框展示旧清单。仅试发改用 35 秒超时，说明按刷新后数据发送，区分 0 单和入队成功。上线前独立核对 ERP 实际构建及代理超时，切勿因前端超时重复试发。

## 获准后分阶段上线与回滚

1. 核查在途任务、时钟、工位能力与配置，备份服务和队列库。114 更新 website/purchase.py、website/qianniu_print.py、website/qianniu_refresh.py 和同版 desktop/lab22/contract22.py（部署到服务实际导入位置），重启 polaris-console。核实 enabled=false、目标仅北极星测试群。管理静态资源另按上文同步。
2. B 机保留旧目录备份，停止旧桥，原路径替换 receiver.py、uplink.py 和 extension/。沿用已有站点凭据路径、上报地址和扩展 ID，指定 --port 18716，仅启动一个桥。不要记录或外传配对信息。先确认 B 客户端已支持 qianniuPrintReminder，本次 0 单不会下发给客户端。
3. 解压扩展必须原地重新加载并确认 tabs、alarms 新权限。待维护空档由现场人员在既有左侧 Edge 的扩展管理页完成，同路径同 ID，不新增副本或重启浏览器。禁止脚本激活、移动或聚焦窗口。用新桥的本机配对信息更新扩展选项，保留唯一订单标签页。无需 F5，下一次授权试发的重载会注入新版脚本。先只核对状态、预览、右侧企微 layoutMask=15。若无安全操作窗口则推迟。禁止并行运行两套扩展或桥。
4. 单独批准后试发一次，核对 runs 和回执，超时不自动补发。定时仍关闭。回滚前停止试发，核对在途任务，再恢复桥、扩展和配对，恢复服务及管理资源，保留队列数据。旧版可能允许正式群试发，回滚后保持目标仅测试群。
