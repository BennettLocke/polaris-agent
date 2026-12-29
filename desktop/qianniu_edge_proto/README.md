# 千牛待打印 · 离线假页原型

仅供本机演练。独立接收端用 Python 标准库，无数据库、桌面控制、订单接口或消息推送。扩展仅有 storage 权限和环回地址请求权限。清单里的千牛候选路径尚未核实，脚本在非本机域名立即返回，不会读取真实页面。接入实店还需另行授权、确认入口和表格字段、验证打印工具口径，并单独评审启用逻辑。

## 离线验证

从仓库根目录执行，依赖需提前装好。最后一项可选，使用本机 Playwright、Chromium 和临时配置目录，不连接已有浏览器。

```sh
python -m pytest tests/test_qianniu_edge_proto.py
node --test desktop/qianniu_edge_proto/reader.test.js
python desktop/qianniu_edge_proto/smoke.py
```

## 获准后在 Edge 演练假数据

1. 在独立测试配置中进入 `edge://extensions` → 开发者模式 → 加载解压缩的扩展，选择本目录下的 `extension/`，记下扩展 ID。
2. 在本目录运行 `python receiver.py 扩展ID`。默认随机端口，可加 `--port 18716`。终端会显示本机假页、汇总地址和一次启动专用的配对码。不要分享终端截图或将码放进 URL。
3. 在扩展详情 → 扩展选项，填入端口和配对码并保存。手动打开终端给出的假页，再自然浏览第 2 页。扩展不翻页、不刷新、不轮询。HTML 模板由接收端替换日期与版本后提供，不能直接用 file URL 测试。
4. 在另一个终端输入以下命令，按提示输入端口和配对码。每次运行只查一次。查询超时或失败请停止使用旧清单。

```sh
python -c "import getpass,urllib.request as u; p=int(input('Port ')); req=u.Request(f'http://127.0.0.1:{p}/summary',headers={'Authorization':'Bearer '+getpass.getpass()}); print(u.build_opener(u.ProxyHandler({})).open(req,timeout=3).read().decode())"
```

5. Ctrl+C 结束接收端，关闭演练标签页，移除测试扩展以清除本机配对信息。登录、扫码、滑块、验证码或异常标记会断开观察并锁定上报，跨页保持。人工核验后重启接收端，用新码重新配对并手动打开新假页。无自动重试，接收端离线时告警可能无法送达。

## 核对样例与边界

- 只见第 1 页应显示「清单不全」。两页各 6 行，按原始行数核页，同页完全重复的子单只计一次。预期 2 包裹，红色 M 2 件、蓝色 L 1 件、白色 S 3 件。B001 今日付款，B003 已取号未打，B008 部分打印，B009 合拆单冲突，B010 缺截止时间。后四项只列人工核对。
- 假页用固定枚举、短编号及北京时间日期。按店铺和包裹分组，再按订单和子单去重。仅统计今日应发及逾期，排除已打印、取消、退款中和自提。匿名代号只在当前汇总内有效。
- 观察器等待 150 毫秒稳定期，只读指定 data 属性。服务启动时生成这一批假数据的源时间与版本。无关 DOM 变化、重读和重放均不续期。查询时超过 300 秒或跨北京时间自然日显示「数据过期」。冻结无法即时感知，页面显示的历史结果不会自动刷新。
- 同一版本必须同筛选、同源时间、同页大小、同总数，逐页校验实际行数。空表、缺页、跨页重复、同页内容变化均拒出数字。更高版本重新收集，旧版和重复页返回 409。真实页面能否提供可靠版本、更新时间和完整分页仍待授权验证。
- 接收端只绑定 127.0.0.1，校验 Host。写入还须匹配扩展 Origin、配对码、JSON 白名单与 64 KiB 上限。汇总需配对码。假页静态内容无需鉴权。仅在可信本机使用。

## 独立模式 · 一次性真实路由结构诊断

以上 `extension/` 仍只处理假页。以下步骤会生成独立的 `schema-extension/`，其中没有订单解析器。仅在获准的电脑上使用。

1. 准备人员从本目录先运行 `start-probe.cmd`（Windows 的 C:\Python314）或 `python -B probe_receiver.py`，保持终端运行。使用 SSH 时执行 `ssh win-build "C:\Python314\python.exe -B C:\Users\chuji\qianniu-edge-ext\probe_receiver.py"`，无需打开桌面窗口。可事先用 `--stage` 只生成目录，正式启动会重新生成本机配对信息。不要复制、输出或提交生成目录里的 config.js。
2. 老板在 Edge 打开 `edge://extensions`，开启开发人员模式。选择「加载解压缩的扩展」，选中 `C:\Users\chuji\qianniu-edge-ext\schema-extension`。无需重启浏览器。已有标签页不会追溯注入，等正常业务下次自然打开匹配页即可，不要求刷新或翻页。

仅匹配 `probe/vocab.json` 中的千牛订单、交易及物流候选路径和其子路径。仅观察顶层页面，稳定 500 毫秒后取一次结构。真实路由、iframe、虚拟表与选择器尚未实测，不匹配时可能没有文件。没有历史补读、轮询、保活、点击或打印。出现登录或验证等拦截标记只写异常标记并停读。

结果在启动脚本旁的 `schema_probe.json`。仅保留固定路径前缀、受控 CSS 类与 data 属性名、已知列头、分页格式和状态。未知值统一为 `<masked>`，不取属性值、单元格正文、查询串或动态路径，不保留原始页。接收端按扩展来源、独立配对、大小及同一词表复核，写一次后退出。已有文件不会被覆盖。完成后人工移除扩展，归档结果。如需另一次授权诊断，重新启动接收端并重新加载扩展。网络错误会停止本次发送，无自动重试。

本地验收使用 `node --test probe.test.js reader.test.js`、仓库根目录的 `python -m pytest tests/test_qianniu_edge_proto.py` 及本目录的 `python probe_smoke.py`。后者用临时无头 Chromium 拦截候选路径并返回内置假 HTML，阻止外部 DNS 解析。
