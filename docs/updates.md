# 北极星 v0.5 在线更新与回退

## 网站管理员操作

1. 在[桌面智能体](https://ai.513sjbz.com/admin/polaris)核对站点、应用版本、更新服务和最近心跳。已有页面请先刷新。普通员工无需执行命令。
2. 选择比当前版本新的运行包，点「在线更新」。核对目标版本和构建号再确认。每台设备同一时间只允许一次切换。尚在排队时可取消，等待领取超过 5 分钟会在设备再次轮询时作废。
3. 设备下载验签、核对依赖、试运行后，会短暂停止接收。确认没有发送结果待核对，备份成功且数据副本通过自检后才切换。新进程通过版本、站点、调度心跳和任务、回执数量检查后显示「已完成」。检查失败会尝试恢复原版。网络中断时，以重新连接后的运行版本和记录为准。
4. 点击「回退到 v…」可返回上一可用的较低版本。只切换运行程序，沿用最新数据、规则与配对。回退后仍能在网站再次升级。回退同样需要网站可达、设备授权和对应的已发布包。不要手工覆盖数据库。
5. 若「未完成」请按记录检查网络、签名、磁盘、任务和依赖。若切换中断，再次启动站点时先恢复原版本指针。后台无法启动时检查本机 station/update-state.json、station/deployment.jsonl 和 logs/station.log。仅管理员在服务已停且数据核对完成后才可离线恢复备份。

## 维护端

- A 首次使用单独的 Windows 账号密钥存储，安装 cryptography 和 pywin32。在仓库根目录运行 `python desktop/sign.py <提交号> --initialize` 只初始化一次。后续使用 `python desktop/sign.py <提交号>`。Ed25519 私钥由本用户 DPAPI 保护，禁止交给网站、B 或 Git。保管好原用户配置文件，丢失后需线下更换信任公钥。
- 签名对象包含固定应用标识、数据结构版本、构建号、版本、长度和 SHA-256。仅从审核后的提交打包 polaris、skills、station.py、pyproject.toml 和 uv.lock。网站维护员通过受控通道将 local/releases 中同名 ZIP 和 JSON 放入独立控制服务的 releases 目录。核对摘要后先放 ZIP、再原子发布 JSON。保留当前及可回退版本，服务账号只读。管理员页面不接收上传、脚本或任意 URL。
- 网站升级只新增 website/updates.py 中的两张表并注册接口。已有站点勿重跑 setup_db.py。在独立环境执行 `python website/test_console.py` 和 `python website/test_updates.py`。替换管理页前校验原有源文件和入口，保留旧资源，最后原子替换入口。回滚页面先还原入口和两份源文件。无任务进行中再还原独立控制服务，保留新增表和记录。
- B 更新程序独立安装在任务账号的 %LOCALAPPDATA%\Polaris\updater。根目录放 bootstrap.py、station.py、publisher.pub、站点配置 station.json（字段 station）和已核对的 uv.lock。desktop 子目录放 release.py 与 updater.py。安装独立 .venv，依赖见 desktop/updater-requirements.txt。site-packages 目录保存当前受信运行环境的离线依赖副本。cache 目录预装基线版签名包和清单，确认基线文件逐一匹配。限定写入权限，使用原有普通账号任务和 desktop/worker.py 启动。无需 Gitee 登录。不要将用户凭据或运行库拷到别的设备。
- v0.5 支持相同依赖锁和数据库结构 2 的业务运行包，包含 Python 业务逻辑、本机面板及内置技能。原生桌面外壳、更新程序、系统依赖、数据库迁移和网站本身另行维护。设备保持至少 600 MiB 可用空间，定期核对历史快照和旧版目录的占用。
- 回归测试先安装更新测试依赖，再执行 `python -m pytest`。验证旧数据与规则保留、重复下发、非法包、授权撤销、校验失败及中断恢复。网站和设备仅用于模拟演练，未开放真实消息与 ERP 写入。
