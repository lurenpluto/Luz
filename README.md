# Luz · 记忆拾光

把光装进相框。Luz 是运行在 BuckyOS 上的个人只读照片相册：原照片留在磁盘原位置，后台建立索引，浏览时按需生成预览。

源码独立维护于 [lurenpluto/Luz](https://github.com/lurenpluto/Luz)，无需克隆或构建 BuckyOS 源码。当前版本为 **0.1.4**，支持一个照片目录；多照片来源与设置页尚未实现。

## 当前功能

- 按文件夹浏览，按照片名或文件夹搜索，按名称或文件修改时间排序，分页加载。
- 索引 JPEG、PNG、WebP、GIF、BMP、TIFF、HEIC/HEIF、AVIF；实际预览格式取决于 FFmpeg 解码能力。
- 缩略图 480px、大图预览 1920px，最多两个并发转换任务，预览缓存上限约 2 GiB。
- 每 30 分钟扫描更新，不计算整个照片库的内容哈希，不跟随 symlink/junction。
- 原图支持 Range/ETag；照片、目录和 API 要求相册 owner 的 BuckyOS 会话。
- 手机或其他电脑通过同一 Zone 地址浏览，Windows 宿主机需保持开机、已登录且磁盘可用。

应用没有上传、修改、移动或删除原图的接口。排序中的时间是文件修改时间，不是 EXIF 拍摄时间。

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| `server.py` | 文件扫描、SQLite 索引、预览缓存、HTTP 接口与身份验证 |
| `web/` | 原生 HTML/CSS/JS 与 SVG 品牌图标 |
| `start.ps1` | 前台开发启动入口 |
| `install_host.py`、`run_service.py` | Windows 后台安装与启动 |
| `gateway.json` | BuckyOS 网关接入规则 |
| `dapp_meta/` | AppDoc 与 PIKG 打包配置 |
| `test_server.py`、`test_gateway.py`、`test_session.mjs` | 后台、网关规则和会话测试 |
| `.local/`、`dapp_dist/` | 本机开发数据与打包产物，均不提交 |

## 环境与依赖

| 依赖 | 用途 |
| --- | --- |
| Python 3.12+ | 后台与测试，仅使用标准库，无 pip 依赖 |
| Node.js 18+ | JavaScript 语法检查与内置测试运行器，不是应用运行依赖 |
| 已安装的 BuckyOS | Control Panel 身份接口、SSO、网关与静态 App 托管 |
| `buckyos` CLI | 构建、验证 PIKG，以及安装应用 |
| FFmpeg | 图片转换，当前安装脚本使用 BuckyOS ext-core 提供的 Windows 可执行文件 |
| CYFS gateway 可执行文件 | 网关规则集成测试 |

`pyproject.toml` 独立声明项目和 Python 版本，没有继承 BuckyOS 的 devkit 依赖。安装了 uv 时可使用 `uv run python ...`；也可以直接运行 Python，不需要先执行 `pip install .`。

当前前端未引入 BuckyOS WebSDK，登录通过已有 SSO 协议，后台调用 `auth.current_identity`。若以后需要 SDK，在本仓库显式声明依赖并记录版本；GitHub Git 源码依赖指定 `main`。

已联调环境为 Windows BuckyOS 0.7.0，CLI 0.7.200；这不是对所有同版本构建的兼容保证。迁移验证结果见 [联调记录](BUCKYOS_TEST_NOTES.md)。

## 开发运行

以下 PowerShell 命令均在 Luz 仓库根目录运行，路径和账号是示例，请按实际环境替换：

```powershell
$env:BUCKYOS_ROOT = 'C:\buckyos'
./start.ps1 -PhotoRoot 'E:\Photos' -Owner 'your-owner' -ZoneHost 'your-zone.example.com'
```

`start.ps1` 从 `BUCKYOS_ROOT` 读取安装位置，也可显式传入 `-BuckyOSRoot`；缺省为 `C:\buckyos`。开发索引和缓存放在仓库的 `.local/`，必须与原照片目录分离。

默认监听 `127.0.0.1:47831`。如果已安装的 Luz 后台正在使用此端口，不要同时启动第二个实例。单独启动前端文件服务器不能验证真实 BuckyOS 登录；正常浏览需要配置下述网关并建立有效会话。

## 安装到 BuckyOS

静态 Web App 和宿主后台分别部署。PIKG 只包含 Web 资源，不会自动安装 Python 后台。

### 宿主后台

确认目标目录、工具和账号配置正确，并先停止原有 Luz 后台：

```powershell
python install_host.py --buckyos-root $env:BUCKYOS_ROOT --photo-root 'E:\Photos' --owner 'your-owner' --zone-host 'your-zone.example.com' --autostart
```

安装器将代码复制到 `<BUCKYOS_ROOT>\local\photo-album\`，在那里保存 `service.json`、日志、索引和缓存；不复制原照片。如果开发索引存在且目标索引尚不存在，会使用 SQLite backup 复制索引。

`--autostart` 为当前 Windows 用户创建名为 `BuckyOS Photo Album` 的登录启动项，并启动当前 Python 的 `pythonw.exe`。这不是 Windows 系统服务，也未接入 node-daemon 的进程收敛。不要使用会被删除的临时 Python 环境安装长期后台。

后台代码复制后独立运行，移动源码仓库不会改变已安装服务的位置。后台升级需要重新运行安装器，卸载静态 App 不会自动停止或卸载宿主后台。

### 网关

将 `gateway.json` 中的 `photo_album` 规则合并到 `<BUCKYOS_ROOT>\etc\post_gateway.yaml`，保留原有配置，并使用现有工具热重载：

```powershell
& (Join-Path $env:BUCKYOS_ROOT 'bin\cyfs-gateway\cyfs_gateway.exe') reload
```

规则只将 Zone 根域、`sys.<zone>`、`photo-album.<zone>` 下的 `/photo-album/*` 转发到本机后台。它不独立开放局域网端口；浏览入口使用 BuckyOS 的域名与 HTTPS。

### 构建应用包

```powershell
$buckyosCli = Join-Path $env:BUCKYOS_ROOT 'bin\buckyos.cmd'
& $buckyosCli pikg build ./dapp_meta
& $buckyosCli pikg pack ./dapp_dist
```

从其他源码目录复制来的 `dapp_dist/` 含有旧路径的构建归属记录，CLI 会拒绝覆盖。请先将旧产物备份到 `.local/`，再重新构建；无需修改应用源码或构建归属记录。

产物为 `dapp_dist/photo-album-0.1.4.pikg`。打包仅使用本仓库的 `dapp_meta/` 和 `web/`，不需要 BuckyOS 源码。

仓库保留已有应用身份 `did:bns:photo-album.lurenpluto-x`、包名 `photo-album` 与版本 0.1.4，以便升级现有 Luz。维护者 DID 是应用发布元数据，不是运行时登录凭据；创建另一应用时，应通过当前 CLI 规则配置自己的身份。GitHub 仓库改名不会自动改变应用身份。

安装到目标 Zone：

```powershell
New-Item -ItemType Directory -Force ./.local | Out-Null
& $buckyosCli app fetch ./dapp_dist/photo-album-0.1.4.pikg --owner 'your-owner' --plan ./.local/install-plan.json --policy local-developer
& $buckyosCli --yes app install ./dapp_dist/photo-album-0.1.4.pikg --plan ./.local/install-plan.json --policy local-developer
```

根据目标 Zone 的安装策略确认实际计划。升级前重新生成计划，不复用旧包的计划。安装后从 BuckyOS 应用列表打开 Luz，或访问 `https://photo-album.<zone>/`。

### 停止与卸载

核对进程命令行后停止该后台，移除当前用户注册表 `Software\Microsoft\Windows\CurrentVersion\Run` 中的 `BuckyOS Photo Album` 项，并从网关配置移除 `photo_album` 规则。宿主运行目录和静态 App 分别清理。不要操作原照片目录。

## 测试

测试使用临时图片和模拟身份服务，不连接真实照片库、不使用 owner 登录凭据。FFmpeg 与 gateway 需要真实可执行文件：

```powershell
$env:PHOTO_TEST_FFMPEG = Join-Path $env:BUCKYOS_ROOT 'tools\store\ext-core\conda\Library\bin\ffmpeg.exe'
$env:PHOTO_TEST_GATEWAY = Join-Path $env:BUCKYOS_ROOT 'bin\cyfs-gateway\cyfs_gateway.exe'
python -m unittest -v test_server test_gateway
node --check web/app.js
node --test test_session.mjs
```

未指定环境变量时，测试尝试从 PATH 查找 `ffmpeg` 和 `cyfs_gateway`。缺少工具会跳过相应用例；跳过不代表验证通过。测试临时 HTTP 服务需要本机 loopback 监听权限。

覆盖身份拒绝、目录边界、中文路径、分页与搜索、真实图片转换、原图未修改、Range/ETag、写请求拒绝、网关路由隔离及会话续期。真实 Zone SSO、浏览器交接与跨设备访问需要单独联调。

## 身份与权限边界

照片接口使用 BuckyOS 会话，后台向本机 Control Panel 验证身份，仅允许配置的 owner 且 `restricted=false`；成功结果最多缓存 10 秒。静态页面不包含照片或目录信息。

桌面与相册使用独立域名 Cookie；桌面启动由系统交接会话，相册 API 返回 401 时前端通过同源 `/sso_refresh` 续期并重试一次。首次直接打开相册域名可能需要登录。

宿主后台以启动它的 Windows 身份运行，直接读取磁盘。当前“只读”和目录边界由应用代码执行，没有配置系统级沙箱或 BuckyOS 目录 ACL 隔离。AppDoc 的空 `permissions` 数组不限制这个独立宿主进程的 Windows 权限。

## 许可证

本项目使用 AGPL-3.0-only，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。BuckyOS、CLI、网关和 FFmpeg 独立安装，其许可证分别适用。
