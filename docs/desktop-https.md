# 北极星桌面版 0.36.0 · 本机设置和 HTTPS 发布

## 工位使用

正式版打开「设置与更新」，将千牛工作台、接待窗和企微主窗摆好，保持可见、非最小化，点击「锁定当前三窗布局」。可再次点击覆盖位置。临时解锁期间，系统最后一次键鼠操作满 5 分钟后恢复原布局。退出程序后移走布局文件可永久解除。测试版不启动窗口守护。

每 250 ms 检查可见顶层窗。只匹配 WXWork 的 WeWorkWindow，以及 AliWorkbench 的 Qt5152QWindowIcon（工作台标题、接待特征或空标题，至少 800×400 逻辑像素）。缺失、重复或屏幕未恢复时跳过相应目标。保护区只移开白名单千牛工具条、ctfmon/CiceroUIWndFrame 和 SogouPY/SGToolBar，不隐藏、不激活、不修改层级。没有可用空间时保留原窗。原 PopupGuard 继续负责 OCR 安全判断和隐藏。其他版本的窗口类、混合 DPI、远程重连和 100 ms 召回目标需在获准的真实桌面单独验收。

运行时窗口内键鼠操作重置 15 秒计时。设置页、模态操作、停机和切换版本期间暂停收起。Ctrl+Alt+P 或双击托盘恢复到主屏居中并临时置顶。可设置 Ctrl、Alt、Shift、Win 中一个或多个加单个英文字母。冲突会提示并保留已生效的热键，F10 仍用于紧急停止。

## 只读下载站

在已有受信任证书的 HTTPS 站点内增加下列 location。预建 /srv/downloads/polaris-agent/{stable,preview}/，发布用户可写，Nginx 仅可读。每个通道只公开 latest.json 和各版 64 位小写十六进制 SHA-256 文件名的 .exe。保留历史文件供下载中的客户端使用。不要将构建目录、密钥、配置和日志放入站点。

```nginx
location ~ "^/downloads/polaris-agent/(stable|preview)/(latest\.json|[0-9a-f]{64}\.exe)$" {
    root /srv;
    limit_except GET { deny all; }
    autoindex off;
    add_header Cache-Control "no-store" always;
    add_header X-Content-Type-Options nosniff always;
    try_files $uri =404;
}
location /downloads/polaris-agent/ { return 404; }
```

将上述正则放在通用正则之前，避免上层 ^~ 抢先匹配。运维检查 nginx -t 后再重载。也可由 polaris-console 提供同路径只读 GET/HEAD，直接返回 200 和原始文件字节，缺失返回 404，无重定向、登录跳转或 HTML 回退。

## 仅供获授权的发布机执行

先递增 build.py 的 VERSION，提交并通过 python -B desktop/app/verify.py。沿用 sign.ps1 已配置的发布身份，不创建或替换密钥。先演练 preview，再审批 stable。两个命令择一，避免对同一版本重复构建。

```powershell
python desktop/app/https_release.py preview
python desktop/app/https_release.py stable --upload polaris-downloads
```

不带 --upload 仅在 build/https/<commit>/<channel>/ 生成哈希命名的程序、内含 RSA-SHA256 签名的 latest.json、供本地核对的 SHA256SUMS。带 --upload 需要预配 OpenSSH 别名、已核验主机指纹、非交互凭据及远端 sha256sum。脚本先上传并校验程序，再原子替换清单。禁止并发发布同一通道。失败时核对临时隐藏文件和当前清单，勿覆盖同版本。发布后通过 HTTPS 下载两文件与 SHA256SUMS 核对，先在隔离环境确认通过自检。服务器回退清单只能停止推广，已升级客户端可用「回退上一版」，修复需升版本。

## 客户端配置

首次需要安装支持该设置的版本。正式版在「设置与更新」填写 https://updates.example.com/downloads/polaris-agent/stable/latest.json 并保存，测试版改用 preview。可先选择本地目录作为备用，目录内文件布局相同。配置位于 %LOCALAPPDATA%\Polaris\desktop\<channel>\，https、source、recall 均为 UTF-8 单行文本，layout.json 仅保存角色、进程、窗口类和矩形。清空 HTTPS 地址并保存可关闭自动检查，保留目录。使用 Gitee 会清空两个源。

启动及每 30 分钟后台检查 HTTPS 清单（上限 4096 字节）。连接失败、超时或域名解析失败才使用备用目录。证书、签名、通道、版本、长度、哈希、程序元数据任一不符均拒绝，禁止 HTTP 降级。程序上限 32 MiB。已验证新版在设置页点「安装并重启」，通过自检、安全停止执行器后切换，账号需重新登录。启动失败沿用原槽位回退。
