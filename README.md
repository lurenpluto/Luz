# Luz · 记忆拾光

把光装进相框。Luz 是运行在 BuckyOS 上的个人只读照片相册：原照片留在磁盘原位置，后台建立索引，浏览时按需生成预览。

源码独立维护于 [lurenpluto/Luz](https://github.com/lurenpluto/Luz)，无需克隆或构建 BuckyOS 源码。当前版本为 **0.8.0**，支持多来源、日期时间轴、目录相册与合集、可携带相册信息，以及独立收藏页。

## 当前功能

- 在设置中添加、重命名、检查更新和移除照片来源，可浏览运行 Luz 的电脑上的目录。
- 全部来源汇总浏览或切换单个来源，选择在当前浏览器中记忆；来源配置在设备之间共享。
- 来源独立扫描，磁盘离线或部分目录不可读时保留未确认的索引和已有预览。
- 相册页识别标准相册、相册合集和年份目录，默认跳过年份层级，按日期倒序混排；支持年份视图、子相册、本目录散片、封面、来源筛选和相册名称搜索。
- 相册与合集内容页保留标题、图片和顶部操作栏；搜索与排序在“筛选”中展开。目录、数量与来源状态集中到“详细信息”侧栏，可直接修改名称、说明和封面，保存到目录内的开放 JSON。
- 从相册或合集打开大图，可在收藏旁点击“设为封面”，仅作用于当前浏览的相册/合集；详情栏仍可选择其他照片或恢复自动封面。
- 大图页的“详细信息”（I）支持标题、说明和平面标签，在右侧直接编辑并点击“保存修改”，正式数据保存到照片旁的 XMP；保留未知元数据与其他语言，外部修改冲突时保留草稿并要求重读。约定和互通验证见 [XMP 照片信息](docs/xmp-photo-metadata.md)。
- 按照片名或文件夹搜索，默认按日期从新到旧显示时间轴；名称和文件修改时间仍可分页排序。
- 独立后台队列渐进补齐 EXIF 拍摄时间、日期来源、显示尺寸与横竖比例；已发现照片无需等待全库元数据完成即可浏览。
- 日期分组、按比例混排、双向连续加载，PC 年月刻度与手机年月面板直接跳转；关闭大图恢复原位置。页面只保留附近的卡片，照片数据缓存最多 12 页。
- 提供年月统计和按年/月分页查询；照片信息标明日期来源，设置页展示待处理与读取失败的数量。
- 索引 JPEG、PNG、WebP、GIF、BMP、TIFF、HEIC/HEIF、AVIF；实际预览格式取决于 FFmpeg 解码能力。
- 缩略图 480px、大图预览 1920px，最多两个并发转换任务，预览缓存上限约 2 GiB。
- 每 30 分钟扫描更新，不计算整个照片库的内容哈希，不跟随 symlink/junction。
- 收藏按用户保存到照片目录的 `.album` JSON，支持跨设备、取消收藏、来源与日期筛选；重建索引可恢复，不改原图或 EXIF。
- 照片支持方向键移动、Enter 打开、Esc 返回、F 收藏、I 照片信息、/ 搜索、? 查看快捷键；手机支持四栏导航与大图横滑切换。
- 原图支持 Range/ETag；照片、目录和 API 要求相册 owner 的 BuckyOS 会话。
- 手机或其他电脑通过同一 Zone 地址浏览，Windows 宿主机需保持开机、已登录且磁盘可用。

应用没有上传、修改、移动或删除原图的接口。照片时间采用拍摄时间、文件名明确日期、最近目录明确日期、文件修改时间的优先级；文件修改时间仍可单独排序。详细字段、年月 API 和处理边界见 [时间与尺寸索引](docs/metadata-index.md)，虚拟时间轴与十万记录性能复现见 [照片时间轴](docs/photo-timeline.md)，目录分类、交互和相册接口见 [相册与合集](docs/albums.md)。

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| `library.py` | 来源管理、索引迁移、文件发现、元数据队列、年月查询与预览缓存 |
| `album_catalog.py` | 相册目录快照、年份折叠、合集计数、日期和封面 |
| `portable_favorites.py` | 照片指纹绑定、收藏旁车、旧收藏备份与迁移 |
| `album_store.py` | 可携带相册 JSON、持久身份、原子写入与冲突检测 |
| `xmp_store.py`、`web/photo-editor.js` | XMP 旁车的安全读写、字段保留与照片信息表单 |
| `metadata.py` | 日期解析、FFprobe 调用、拍摄时间和显示尺寸提取 |
| `server.py` | HTTP 接口、身份验证和来源管理请求校验 |
| `web/` | 原生 HTML/CSS/JS 与 SVG 品牌图标 |
| `start.ps1` | 前台开发启动入口 |
| `install_host.py`、`run_service.py` | Windows 后台安装与启动 |
| `gateway.json` | BuckyOS 网关接入规则 |
| `dapp_meta/` | AppDoc 与 PIKG 打包配置 |
| `test_server.py`、`test_sources.py`、`test_gateway.py`、`test_session.mjs`、`test_source_ui.mjs` | 后台、网关规则和会话测试 |
| `.local/`、`dapp_dist/` | 本机开发数据与打包产物，均不提交 |

## 内容与详情

电脑上照片和相册详情显示在右侧，宽屏内容区随之收窄；窄屏使用覆盖式侧栏，手机使用可收起的底部详情抽屉。I 展开/收起详情，Esc 优先收起详情再关闭大图；输入文字时不会触发照片切换或收藏快捷键。详情打开后，左右切图会同步显示当前照片的信息。

说明和标签默认只占一行，聚焦后展开输入，保存按钮改为紧凑样式。仍需点击保存，失焦不会自动写入。

未保存的修改会按照片/相册暂存在当前页面内存中，收起详情、切图和页面内切换后可恢复；刷新网页或关闭浏览器会丢失未保存草稿。明确点击“保存修改”才写旁车。外部修改导致版本冲突时保留可复制的草稿，要求主动重读，不覆盖其他软件的数据。相册封面快捷操作不提交未保存的名称和说明。

照片详情使用已有索引展示日期及其来源、尺寸、文件大小、来源、目录和编辑版本关系；GPS 使用 ExifTool 按需读取。设置中启用 Google Maps 或高德后，只有打开有 GPS 的照片详情才查询国家/省州/城市并显示静态小地图，点击可打开完整地图；未启用时保留坐标和 OpenStreetMap 外链。没有全库在线查询，未新增相机参数。原图及 JSON/XMP 保存格式不变；schema8 增加可重建的位置缓存，详见 [位置读取](docs/metadata-index.md#gps-位置读取071)。

## 照片来源与设置

顶部“照片来源”切换全部或单个来源；搜索、文件夹和数量随之切换，分页回到第一页，搜索词和排序保留。设置页可通过右上角“设置”或选择器中的“管理照片来源…”打开。设置页汇总来源数、已收录照片数及需要检查/正在整理的来源，来源卡片显示各自状态。

添加来源时，填写完整路径或点击“浏览…”选择目录，设置显示名称及是否包含子文件夹。目录浏览始终发生在运行 Luz 的电脑上，在手机访问时也不会打开手机文件选择器。选择或粘贴路径后自动建议文件夹名称；手动修改过的名称不会被后续路径选择覆盖。加入后显示确认反馈并立即后台索引，发现照片后即可浏览。日期和尺寸由单独的后台队列补齐，整理期间使用可用日期，时间排序可能逐步调整。重复目录和父子目录重叠会被拒绝，并提供前往已有来源的入口。提交期间表单暂时锁定，避免重复操作。

来源卡片提供浏览照片、检查更新/重试连接、编辑名称和移除。当前编辑只修改名称；更换目录通过添加新来源、移除旧来源完成。刷新页面只更新视图，“检查更新”才主动发起磁盘扫描。最多两个来源同时扫描，扫描中的来源重复请求不会创建第二个扫描任务。

移除前会显示目录和确认说明。移除会取消扫描并删除该来源的活动索引，回收对应预览缓存，不删除或修改原照片；正在使用的缓存文件会在后续清理时回收。移除当前来源后选择器回到全部来源，移除最后一个后显示添加入口。

目录离线时标记“目录不可用”，保留已有计数与缓存预览；未缓存的预览和原图会提示暂不可用。磁盘重新连接后点击“重试连接”。访问失败的扫描不会把未确认的记录当作已删除照片。全部来源视图也会提示离线或未完成的来源，不必逐个切换才发现问题。

首次连接中、尚未添加来源、等待/正在扫描、扫描完成但没有照片、搜索无结果和目录离线分别显示对应说明与后续操作。扫描只显示已发现数量，不推测百分比或剩余时间。后台连接失败时显示重新连接入口，不把失败当作空图库。手机布局将来源操作排列为两列，支持窄屏目录选择与确认；状态未变化时保留提示和按钮，避免轮询打断键盘操作。

## 环境与依赖

| 依赖 | 用途 |
| --- | --- |
| Python 3.12+ | 后台与测试，仅使用标准库，无 pip 依赖 |
| Node.js 18+ | JavaScript 语法检查与内置测试运行器，不是应用运行依赖 |
| 已安装的 BuckyOS | Control Panel 身份接口、SSO、网关与静态 App 托管 |
| `buckyos` CLI | 构建、验证 PIKG，以及安装应用 |
| FFmpeg / FFprobe | 图片转换及首帧元数据探测，复用 BuckyOS ext-core 中同目录的工具；没有新增 Python 包 |
| ExifTool | 读取照片内嵌 GPS；native 实测 13.55，不作为 Python 包安装，仅调用只读参数 |
| CYFS gateway 可执行文件 | 网关规则集成测试 |

`pyproject.toml` 独立声明项目和 Python 版本，没有继承 BuckyOS 的 devkit 依赖。安装了 uv 时可使用 `uv run python ...`；也可以直接运行 Python，不需要先执行 `pip install .`。

GPS 工具由 [ExifTool 官方安装说明](https://exiftool.org/install.html) 获取。Windows 解压完整发行目录，将 `exiftool(-k).exe` 改名为 `exiftool.exe`，保留同级 `exiftool_files/`；不能只复制 EXE。启动指定 `start.ps1 -ExifTool 'C:\tools\exiftool\exiftool.exe' ...`，或 `python server.py --exiftool <路径> ...`；也支持 `LUZ_EXIFTOOL` 环境变量或 PATH。`install_host.py --exiftool <路径> ...` 保存到 native 配置，后续升级保留已有路径。GPS 缺少工具时只提示位置不可用，其他相册功能仍可使用。ExifTool 不放入 Web PIKG，也不自动联网下载；分享 native 服务时需要同时准备这个工具。Windows 也支持 Perl 版，但需 PATH 中已有 Perl；推荐独立 Windows 包。

当前前端未引入 BuckyOS WebSDK，登录通过已有 SSO 协议，后台调用 `auth.current_identity`。若以后需要 SDK，在本仓库显式声明依赖并记录版本；GitHub Git 源码依赖指定 `main`。

已联调环境为 Windows BuckyOS 0.7.0，CLI 0.7.200；这不是对所有同版本构建的兼容保证。迁移验证结果见 [联调记录](BUCKYOS_TEST_NOTES.md)。

## 开发运行

以下 PowerShell 命令均在 Luz 仓库根目录运行，路径和账号是示例，请按实际环境替换：

```powershell
$env:BUCKYOS_ROOT = 'C:\buckyos'
./start.ps1 -PhotoRoot 'E:\Photos' -Owner 'your-owner' -ZoneHost 'your-zone.example.com'
```

首次运行可以省略 `-PhotoRoot`，登录后从设置页添加来源；提供时仅用于首次初始化。

`start.ps1` 从 `BUCKYOS_ROOT` 读取安装位置，也可显式传入 `-BuckyOSRoot`；缺省为 `C:\buckyos`。开发索引和缓存放在仓库的 `.local/`，必须与原照片目录分离。

默认监听 `127.0.0.1:47831`。如果已安装的 Luz 后台正在使用此端口，不要同时启动第二个实例。单独启动前端文件服务器不能验证真实 BuckyOS 登录；正常浏览需要配置下述网关并建立有效会话。

## 容器交付试验

完整前后端单包的构建与验证见 [容器交付](container/README.md)。Windows 的安装挂载校验存在已复现阻塞，当前仍使用下述 native 部署流程，不能把试验包视为已完成图库接入的发行版本。

## 安装到 BuckyOS

静态 Web App 和宿主后台分别部署。PIKG 只包含 Web 资源，不会自动安装 Python 后台。

### 宿主后台

确认目标目录、工具和账号配置正确，并先停止原有 Luz 后台：

```powershell
python install_host.py --buckyos-root $env:BUCKYOS_ROOT --photo-root 'E:\Photos' --owner 'your-owner' --zone-host 'your-zone.example.com' --autostart
```

`--photo-root` 可以省略，创建空照片库后从设置中添加来源。已有来源保存在 SQLite 中，重新安装时不会用此参数覆盖它们。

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

产物为 `dapp_dist/photo-album-0.8.0.pikg`。打包仅使用本仓库的 `dapp_meta/` 和 `web/`，不需要 BuckyOS 源码。

仓库保留已有应用身份 `did:bns:photo-album.lurenpluto-x`、包名 `photo-album`，版本更新为 0.8.0，以便升级现有 Luz。维护者 DID 是应用发布元数据，不是运行时登录凭据；创建另一应用时，应通过当前 CLI 规则配置自己的身份。GitHub 仓库改名不会自动改变应用身份。

安装到目标 Zone：

```powershell
New-Item -ItemType Directory -Force ./.local | Out-Null
& $buckyosCli app fetch ./dapp_dist/photo-album-0.8.0.pikg --owner 'your-owner' --plan ./.local/install-plan.json --policy local-developer
& $buckyosCli --yes app install ./dapp_dist/photo-album-0.8.0.pikg --plan ./.local/install-plan.json --policy local-developer
```

以上 `--plan` 是首次安装流程。升级已有应用时不传 fresh-install 计划，直接预检和安装新包：

```powershell
& $buckyosCli --yes app install ./dapp_dist/photo-album-0.8.0.pikg --dry-run --policy local-developer
& $buckyosCli --yes app install ./dapp_dist/photo-album-0.8.0.pikg --policy local-developer
```

根据目标 Zone 的安装策略确认实际升级范围。安装后从 BuckyOS 应用列表打开 Luz，或访问 `https://photo-album.<zone>/`。

### 停止与卸载

核对进程命令行后停止该后台，移除当前用户注册表 `Software\Microsoft\Windows\CurrentVersion\Run` 中的 `BuckyOS Photo Album` 项，并从网关配置移除 `photo_album` 规则。宿主运行目录和静态 App 分别清理。不要操作原照片目录。

## 从 0.1.4 升级

升级需同步更新宿主后台和静态 Web App：先停止原后台，通过安装器复制 `server.py`、`library.py`、`metadata.py`、`album_catalog.py`、`run_service.py` 与全部 Web 文件，再安装新的 PIKG。两部分需使用同一版本；本仓库的构建与测试不会自动执行这些安装操作。

首次读取旧索引时，在同一数据目录生成 `library-v1-backup.sqlite`，随后以事务迁移来源、照片和文件夹表。旧目录成为“我的照片”，照片 ID 与已生成的预览继续可用，原图不搬动。迁移需要额外空间保存索引备份和新增数据库索引；备份不包含原照片。

来源管理不再由启动参数决定：即使旧 `service.json` 仍有 `photo_root`，移除来源后重启也不会自动重新添加。升级后停止服务再处理回滚；不能直接用 0.1.4 后台打开新索引。恢复旧版本时应使用旧索引备份，并留存升级后的数据库。备份单独保留，不随设置中的移除来源操作删除。

## 时间与尺寸索引升级

已有 0.2.0 索引首次升级到 schema 3 时，先备份为同目录的 `library-v2-backup.sqlite`，再补充列和查询索引。照片 ID、来源与预览缓存继续保留；旧记录先用文件修改时间提供可查询的初始日期，再在后台逐批读取真实元数据。迁移只处理索引库，不同步遍历原照片；数据库备份和建索引仍需要时间与额外磁盘空间。

元数据待处理状态保存在 SQLite，重启可继续；未变化且已成功的照片不重复探测。目录离线保留队列，重连后检查更新继续处理；坏图、超时或缺少 FFprobe 会保留可用日期与未知尺寸，不阻塞其他照片。FFprobe 缺失时补齐现有工具包并重启后台，再检查更新。

## HEIC 预览修复（0.3.1）

保留现有 FFmpeg/FFprobe，无新增依赖。HEIC 拼图使用完整主图尺寸和旋转信息生成 JPEG 预览，避免缩放滤镜与 FFmpeg 自动拼图冲突。首次升级会仅将 HEIC/HEIF/AVIF 旧尺寸记录放回后台队列，并更新这些格式的预览缓存键；照片 ID、来源、收藏与其他格式缓存保留，无需移除或重新添加来源。原图继续只读，刷新页面即可按需重新生成预览，不必等全库索引完成。若 FFprobe 没有提供主图 EXIF 日期，仍按文件名、最近目录、修改时间回退，不把图块尺寸当成整张照片。

## 收藏与交互

收藏随照片目录保存在 `.album/users/<owner_key>/favorites/<asset_id>.json`，原版和编辑版共享持久身份。新收藏先写文件并回读确认，SQLite用于查询；取消收藏保留明确的false记录。整个目录与旁车复制到新位置，以同一用户/Zone的新索引导入后可以恢复；移除来源不删除旁车。详见 [可携带收藏](docs/portable-favorites.md)。

旧收藏升级前备份为 `library-v6-backup.sqlite` 并导出 `favorites-v6-export.json`，逐条迁移，成功前保留旧记录。离线或只读目录会显示待迁移状态，设置页可以重试；迁移完成前暂不允许移除对应来源。新收藏写入失败不会静默存回私有数据库。

0.8.0 沿用 schema 7；从 schema 6 升级前生成 `library-v6-backup.sqlite`，从 schema 5 升级前生成 `library-v5-backup.sqlite`，从 schema 4 升级前生成 `library-v4-backup.sqlite`，从 schema 3 升级前生成 `library-v3-backup.sqlite`。从 v1/v2 直接升级保留对应旧版备份。回滚应停止后台并恢复升级前代码和数据库，不能让旧代码打开新版数据库。升级前额外备份运行目录的代码、配置与数据库；原图和可再生预览缓存无需复制。收藏 API、失败处理、键盘与性能复现见 [收藏与体验验收](docs/favorites.md)。

## 测试

测试使用临时图片和模拟身份服务，不连接真实照片库、不使用 owner 登录凭据。FFmpeg 与 gateway 需要真实可执行文件：

```powershell
$env:PHOTO_TEST_FFMPEG = Join-Path $env:BUCKYOS_ROOT 'tools\store\ext-core\conda\Library\bin\ffmpeg.exe'
$env:PHOTO_TEST_GATEWAY = Join-Path $env:BUCKYOS_ROOT 'bin\cyfs-gateway\cyfs_gateway.exe'
python -m unittest -v test_server test_gateway test_sources test_container test_metadata test_timeline test_albums test_favorites test_heif test_edits test_album_metadata test_portable_favorites test_xmp
node --check web/app.js
node --check web/timeline.js
node --check web/albums.js
node --check web/album-editor.js
node --check web/favorites.js
node --check web/photo-editor.js
node --test test_session.mjs test_source_ui.mjs test_timeline.mjs test_albums.mjs test_favorites.mjs test_album_editor.mjs test_photo_editor.mjs test_maps.mjs
```

未指定环境变量时，测试尝试从 PATH 查找 `ffmpeg` 和 `cyfs_gateway`。缺少工具会跳过相应用例；跳过不代表验证通过。测试临时 HTTP 服务需要本机 loopback 监听权限。

新增索引测试覆盖日期优先级与无效日期、拍摄时区、旋转尺寸、首批照片渐进可见、元数据阻塞时列表可用、重启续处理、离线恢复、文件变化竞态、稳定分页与年月接口鉴权。真实格式用例验证 JPEG EXIF 与 PNG/WebP/GIF/BMP/TIFF 尺寸；设置 `PHOTO_TEST_HEIC` 为本机 HEIC 样本绝对路径，可运行只读 HEIC HTTP 预览回归。未配置时该用例明确跳过，不算通过。0.3.1 已验证实际 HEIC 拼图的横竖图、旋转和大小预览；其他 HEIF/AVIF 编码变体仍取决于 FFmpeg 支持。

既有测试覆盖旧索引迁移、来源增删与重命名、重启恢复、离线缓存、扫描取消、同名文件与跨来源分页、同源管理请求、身份拒绝、目录边界、中文路径、分页与搜索、真实图片转换、原图未修改、Range/ETag、写请求拒绝、网关路由隔离及会话续期。前端状态测试覆盖连接中与失败、首次使用、扫描与空目录、来源离线、搜索及子文件夹范围。真实 Zone SSO、浏览器交接与跨设备访问需要单独联调。

## 身份与权限边界

照片接口使用 BuckyOS 会话，后台向本机 Control Panel 验证身份，仅允许配置的 owner 且 `restricted=false`；成功结果最多缓存 10 秒。静态页面不包含照片或目录信息。

桌面与相册使用独立域名 Cookie；桌面启动由系统交接会话，相册 API 返回 401 时前端通过同源 `/sso_refresh` 续期并重试一次。首次直接打开相册域名可能需要登录。

宿主后台以启动它的 Windows 身份运行，直接读取磁盘。新增来源管理只改变应用自己的配置和索引；POST 请求要求 owner 身份、JSON 内容以及同源校验。原图接口仍拒绝写入。

当前“只读”和目录边界由应用代码执行，没有配置系统级沙箱或 BuckyOS 目录 ACL 隔离。AppDoc 的空 `permissions` 数组不限制这个独立宿主进程的 Windows 权限。

## 许可证

本项目使用 AGPL-3.0-only，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。BuckyOS、CLI、网关和 FFmpeg 独立安装，其许可证分别适用。

## 原尺寸查看与编辑版（0.3.2）

“查看原图”在当前大图页切换到原尺寸，可以滚动或在手机上滑动查看细节，再点“适应窗口”返回。HEIC 等浏览器无法直接展示的格式按原尺寸转换为 JPEG 缓存；不修改源文件。只有“下载原图”会下载当前照片的原始文件。原尺寸模式下方向键用于平移，上一张/下一张按钮继续可用。

同一目录中明确配对的 `IMG_9281.HEIC` 和 `IMG_E9281.HEIC` 只展示编辑版；没有实际编辑图的 `.AAE` 不会导致原图被隐藏。相册封面、计数、搜索、时间轴和收藏使用一致的可见照片集合。迁移、识别边界和复现见 [编辑版与原图查看](docs/edited-photos.md)。


## 可携带相册信息

进入标准相册或合集，点击“编辑相册”可修改显示名称、说明及封面。封面可从当前相册和子相册中搜索、分页挑选，也可恢复自动选择。名称不改真实文件夹名称，原照片字节不变。

明确保存时才创建 `.album/album.json`；指定封面所需的独立身份按需写入照片所在目录的 `.album/items/<UUID>.json`。这些是用户数据，应随照片目录备份；移除 Luz 来源不会删除它们。SQLite 只缓存这部分信息，复制目录后用新索引导入可恢复。只读来源仍可浏览，保存失败不会静默写到应用私有数据库。

遇到其他程序修改 manifest，保存返回冲突并保留草稿，需要重新加载；不支持的版本和坏文件不会覆盖。收藏随目录保存；0.8.0 还支持照片 XMP 标题、说明与标签，见 [XMP 照片信息](docs/xmp-photo-metadata.md)。

完整设计见 [可携带相册数据设计](docs/portable-album-data.md)，字段和读写约定见 [相册 manifest v1](docs/album-manifest.md)。本地示例交互：`python tools/album_metadata_fixture.py`，只使用 `.local/album-metadata-demo` 的示例照片。


## 城市与小地图（0.8.0）

打开设置，在“地图与位置”选择服务并填写自己的 API Key，勾选“打开照片详情时查询城市”，可另选“同时显示小地图”。保存不会调用服务；默认关闭，未配置不影响已有 GPS 与照片浏览。密钥不用发到聊天中，不写进 Git 或 PIKG。

Google Maps：在自己的 Google Cloud 项目启用 **Geocoding API** 与 **Maps Static API**，开通结算，并给 Key 设置这两个 API 的限制。调用从 Luz 后台发出，不能使用仅限浏览器 Referer 的 Key；如出口 IP 固定，可再限制该 IP。两项服务均按对应计费规则使用，此版本不是免费的 Maps Embed iframe。高德使用 **Web 服务 API** 类型 Key，包含官方 GPS 坐标转换、逆地理编码、静态地图；第一版不自动按国家切换服务。

只有照片详情展开、GPS已就绪且服务已启用时，才向所选服务发送坐标。原图、文件名、目录及相册账号不发送；地图图片经已鉴权的 Luz 后台返回，网页不拿到 Key。城市失败不阻止地图尝试；断网/额度不足显示错误与手动重试，已有照片继续浏览。关闭详情或切图后不再挂载旧结果；已经发出的外部请求不能撤回。

Key保存在后台data/map-settings.json，普通用户native进程的磁盘权限边界与其他本机配置相同。读取设置只返回“已配置”状态和revision；留空保留同服务的Key，换服务需填对应Key，清除会禁用查询。升级安装保留该文件。不要将带Key的运行目录或备份公开分享。

供应商返回的地址和地图不写入照片、旁车、SQLite或磁盘缓存；只合并正在进行的同坐标查询，重新打开详情可能再次计费。每进程最多2个外部并发、每秒3次/每分钟60次请求，上限是本地保护，不代替账号总额度设置。地图数据保留供应商归属及图片自带标识。API与验证边界见 [地图接入说明](docs/photo-maps.md)。
