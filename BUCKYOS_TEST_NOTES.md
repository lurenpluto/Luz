# Luz 的 BuckyOS 联调记录

此文档记录可复用的系统接入结论。个人部署地址、照片清单、安装任务标识和本机备份保留在忽略的 `.local/` 中。

## 2026-11-27：native 时间与尺寸索引

- 新增 `metadata.py`，复用现有 FFmpeg 包中的 FFprobe，读取拍摄时间、时区与显示尺寸；没有新增 Python 包。
- 文件发现和持久元数据队列分离，支持重启续处理、错误隔离、离线重连和文件变化检测。
- SQLite schema 3，v2 升级前备份；保留照片 ID 与缓存键。新增照片时间排序、年月统计/过滤和分页版本校验。
- Windows 安装器与容器试验的 payload 同步加入新模块；应用身份与 native 运行方式不变。
- 验证：45 项 Python 测试、22 项 Node 测试通过，无跳过；真实 JPEG EXIF/旋转及 PNG/WebP/GIF/BMP/TIFF 尺寸通过。浏览器使用隔离的临时示例图库验证渐进浏览和处理后的信息更新，无脚本错误。
- 未部署、未验证真实图库和真实 Zone；BuckyOS CLI/API 与内置 skills 未改变，无需更新系统手册。接口、性能测量和未验证项见 [时间与尺寸索引](docs/metadata-index.md)。

## 2026-11-27：native 照片来源交互完善

- 继续使用现有 native 后台与来源 API，完善首次添加引导、设置页来源汇总、扫描数量、空目录/搜索无结果及离线提示。
- 目录选择自动建议显示名称，保留手动命名；添加/重命名/移除有结果反馈，提交中避免重复操作，移除确认包含照片记录数量。
- 全部来源视图也提示需要检查的目录；空图库与连接失败分开处理。扫描进度不显示未经测量的百分比；未变化状态不重复重建提示，打开大图时暂缓后台替换照片列表。
- 调整桌面和手机来源卡片、目录表单及按钮布局；前端资源查询版本更新为 0.2.0-ux1，应用发行版本仍为 0.2.0。
- 未改变后台 API、索引结构、应用身份或第三方依赖。BuckyOS CLI/API 与分发 skill 未变，无需更新系统手册；本仓库 README 与测试入口已同步。

验证结果：

- `python -m unittest -v test_server test_gateway test_sources test_container`：23 项通过，无跳过；使用已有 FFmpeg 和 gateway 及临时图片。
- `node --check web/app.js`、`node --test test_session.mjs test_source_ui.mjs`：语法检查通过，19 项测试通过（含 10 项新增来源状态回归）。
- 本机浏览器使用仅绑定 loopback 的临时预览、测试身份及六张合成图片，验证首次添加、目录浏览、名称自动填写与手动名称保留、重命名、重复目录恢复入口、来源切换、扫描到空目录的状态转换、断盘后的缓存大图、重连、移除取消/确认、移除最后一个来源后刷新，以及后台断连时不显示添加引导。
- 检查 1280px 桌面、390px 与 320px 窄屏布局；窄屏无横向溢出，来源操作按钮至少 44px 高。正常流程未观察到浏览器脚本错误。
- 临时预览已停止，六张合成原图的内容哈希均保持不变。
- `buckyos pikg build ./dapp_meta` / `buckyos pikg pack ./dapp_dist` 成功，静态 PIKG validation passed；打包不依赖 Docker。

本轮未覆盖安装已运行的 Luz，也未验证真实 Zone SSO、真实手机或私人图库。浏览器尺寸模拟与测试身份不替代这些部署后的验收。

## 2026-11-26：容器单包交付验证

完整记录见 [container/VALIDATION.md](container/VALIDATION.md)。独立试验 App 的打包、无照片挂载的安装与升级、实际页面和匿名拒绝已验证。标准照片挂载在 Windows verify 阶段拒绝 /photos；直接 WSLC 的只读合成图片测试通过，不能替代平台安装闭环。现有 native Luz 与真实图库保持不变。

## 2026-11-26：0.2.0 设置与多照片来源

- 新增设置页、宿主目录浏览、来源添加/重命名/移除/检查更新、全部或单来源浏览。
- 来源配置统一持久化到 SQLite；每个来源独立扫描，失败时保留未确认记录。原照片接口继续只读。
- 旧索引迁移前备份，事务迁移后保留照片 ID 和旧预览。移除最后一个来源后重启保持空库。
- Windows 原生后台与 BuckyOS owner 身份接入方式保持不变；无新第三方依赖，也没有新增系统级目录权限隔离。
- 修改了应用自己的接口、索引结构和安装文件清单。BuckyOS 的 CLI/API、共享类型和内置 skill 接口未变，系统手册无需调整；本仓库 README、AGENTS 和测试命令已同步。

实际旧索引的临时副本验证：149,772 条照片的 ID、相对路径、文件夹、名称、大小、mtime 和 generation 全部保留，数据库完整性与外键检查通过；首屏查询约 31 ms，包含复制、迁移与核对的整次检查约 26.5 秒。这是本机单次测量，不是性能保证。验证没有读取原照片或修改原索引，临时副本已清理。

本机浏览器使用测试身份与虚构照片目录，验证了目录选择、添加、重复目录提示、来源切换、刷新后恢复选择、重命名、移除确认/取消、移除最后一个来源、空库添加、离线缓存预览和重新连接。390px 手机布局与 1280px 桌面布局已检查，控制台无错误；不代表真实手机或 BuckyOS SSO 的端到端验证。

最终回归：`python -m unittest -v test_server test_gateway test_sources` 20 项通过（无跳过，使用真实 FFmpeg 与 gateway）；`node --check web/app.js` 及 `node --test test_session.mjs` 9 项通过。`buckyos pikg build ./dapp_meta`、`buckyos pikg pack ./dapp_dist` 成功，0.2.0 包校验通过。未更新真实安装环境；真实 Zone 的新管理接口、SSO 及真实照片库重新扫描仍需部署后验证。

## 2026-11-26：独立仓库迁移

Luz 从 BuckyOS 工作目录独立为 [lurenpluto/Luz](https://github.com/lurenpluto/Luz)。保持 0.1.4、已有 App DID、`photo-album` 包名、相册路由、索引结构和应用行为。

- 后台与前端源码保持原布局；运行不依赖原仓库路径。
- 增加独立 Python 项目配置、许可证、贡献者说明和开发约定。
- 测试工具通过环境变量或 PATH 发现，移除个人安装盘符默认值。
- 构建产物、运行配置、索引、缓存和私人联调备份均排除在 Git 外。
- 多照片来源和设置页属于后续工作，本次未实现。
- 沿用 BuckyOS 的现有身份接口、PIKG 和网关配置格式；未改变系统 CLI/API、共享类型或内置 skill 命令。应用部署说明由本仓库 README 维护，无需修改 BuckyOS 分发手册。

迁移验证使用临时图片，不安装新包、不更新运行中的后台、不修改原照片。

| 验证 | 结果 |
| --- | --- |
| Python 3.12.6：`python -m unittest -v test_server test_gateway` | 5 项通过，无跳过；使用已安装的 FFmpeg 与真实网关规则解析器 |
| Node.js 24.2.0：`node --check web/app.js` | 通过 |
| `node --test test_session.mjs` | 6 项通过，无跳过 |
| Python AST、JSON/TOML、版本与相对路径、文档本地链接 | 通过 |
| BuckyOS CLI 0.7.200：`pikg build ./dapp_meta` / `pikg pack ./dapp_dist` | 通过，PIKG validation passed，仅打包静态 Web 资源 |
| 后台源码与已安装版本 SHA-256 对照 | 一致，业务代码未改动 |

迁移后首次构建发现复制的 `dapp_dist/` 归属清单仍指向旧源码目录，CLI 返回 `UNSAFE_DIST_TARGET`。将旧产物完整备份到忽略的 `.local/` 后重新构建成功，未修改 CLI 的归属检查。构建时 CLI 提示未发现 Docker；静态 Web 打包不依赖 Docker，两个构建命令均成功。

未执行真实 Zone 的重新安装、后台重启、浏览器端到端验证或 uv 运行验证；本次保持现有部署。

## Desktop 图标地址解析

历史安装的 Desktop 将 `/icon.svg` 提前视为同源地址，忽略 App web host；请求落到桌面域名后得到 HTTP 200 的 HTML 回退页，导致默认图标。

Luz 0.1.4 使用 `presentation.links.app_icon_url = "icon.svg?v=0.1.4"`，当前已安装解析器能正确得到应用域名。用户已确认图标正常显示。

系统修复及六项回归测试提交给 BuckyOS 上游维护，位置为 Desktop 的 `src/shared/presentation/model.ts`；Luz 不携带系统源码副本。初次排查时旧 checkout 的实现位于 `src/presentation/model.ts`。检查图标时应同时核对最终域名、Content-Type 和图片内容，不能仅依据 HTTP 200 判断成功。

## 登录与跨设备访问

从桌面启动应用需要系统的 `auth.prepare_app_launch` / `/sso_callback` 交接。相册子域名使用自己的会话 Cookie；直接复制页面或图片地址不会复制登录状态。

当前 API 续期流程为：401 后调用同源 `/sso_refresh`，成功后仅重试一次，并合并并发续期请求。用户已确认浏览器登录后可打开相册。自动化会话测试使用模拟响应，不能替代真实过期会话与手机实机验证。

照片后台只允许配置的 owner，不使用 NFS 文件服务的目录 ACL。后台直接访问 Windows 文件的能力由启动账户决定。

## 安装后的 staging lease 清理警告

历史升级中，安装任务成功且实际资源更新后，CLI 曾报告：

```text
warning: failed to release PIKG staging lease: RPC call error: Failed due to reason: staging handle expired
```

当时没有发现安装失败。租约过期与释放逻辑的根因尚未确认；此记录不是已修复结论。

## 历史浏览器内容差异

品牌更新时曾出现内置验证浏览器显示旧内容，而本机网关和另一个 HTTPS 客户端返回新版内容的现象。没有足够证据归因于 BuckyOS、网关或浏览器，也不与已定位的图标地址解析问题混为一谈。


## 2026-11-27：照片时间轴与十万索引验证

提交第二步索引：`d4bd813`。第三步接入默认日期时间轴、按比例照片行、双向虚拟加载、PC/手机年月定位、大图返回与索引更新锚点。照片 API 新增 `previous_date`、`anchor` 和 `anchor_offset`；数据库保持 schema 3，安装器和试验包包含 `timeline.js`。

50 项 Python、32 项 Node 测试通过，无跳过；包含真实 FFmpeg/FFprobe 和网关回归。浏览器用十万条合成 SQLite 记录及公开示例图验证桌面、390px 和 320px 布局、跨年定位、搜索、连续加载、返回和更新定位。数据缓存最多 720 条，测试中照片卡片峰值 120，单次绘制逻辑最高约 14 ms，未记录到超过 50 ms 的长任务。详细测量范围与复现命令见 `docs/photo-timeline.md`。

未安装或重启真实 Luz/BuckyOS；未读取私人图库。实体手机、真实公网网络、冷预览批量生成及 HEIC/HEIF/AVIF 大图库吞吐尚未验证。本轮未修改 BuckyOS CLI/API、共享类型或系统分发 skill，系统手册无需更新；本仓库 README、AGENTS、接口文档和安装清单同步维护。


## 2026-11-27：相册、合集与年份目录

时间轴已提交为 `0395ee1`。第四步将目录索引接为相册卡片页，默认展开年份，保留事件合集与本目录散片；支持封面、活动/年份视图、相册搜索、合集全部照片、面包屑和返回位置。相册 API 改为分页与层级响应，照片/年月 API 增加 direct 精确目录筛选；新增目录封面索引，schema 仍为 3。native 与试验包的复制清单已加入 `album_catalog.py`、`albums.js`。

62 项 Python、42 项 Node 回归通过，无跳过；桌面与 390px/320px 浏览器检查完成。十万条合成照片形成 5,406 个相册，首次聚合约 520 ms，缓存分页约 21 ms，接口每页 60 个卡片。复现与测试边界见 `docs/albums.md`。

未更新运行中的 Luz 或 BuckyOS，没有读取或修改私人图库，没有新第三方依赖。仅原有本地 API 扩展，未修改 BuckyOS 协议、CLI 或共享类型，系统分发 skills 不受影响；README、AGENTS 和相关接口文档已同步。真实设备、公网 SSO 和原图库冷预览仍未验证。


## 2026-11-27：0.3.0 收藏、键盘、移动端与真实部署

前一批相册功能已提交 `1535d32`。本批收藏使用 Luz SQLite schema 4，复用 owner 鉴权及同源写入边界，提供收藏页、星标、F 快捷键、跨设备状态读取与失败重试。补充照片/相册键盘导航、手机四栏导航、大图工具栏与手势判定。修复星标样式覆盖时间轴绝对定位以及保存期间关闭/重开大图的竞态。

完整 Python 70 项通过；收藏查询优化及 payload 清单修改后相关 35 项再次通过；Node 51 项通过，脚本语法检查通过，无跳过。真实 FFmpeg 与 gateway 由环境变量显式指定。详细接口、限制与性能结果见 `docs/favorites.md`。没有第三方依赖、BuckyOS 系统协议或共享类型变更；本仓库 README/AGENTS/索引和相册文档已同步，BuckyOS 内置技能无实现变更，不需要修改。

真实安装从 0.1.4 升至 0.3.0，原索引 149,772 条，升级前代码/配置/数据库备份置于 `.local/runtime-backups/`，定位记录在 `.local/latest-runtime-backup.json`；SQLite quick_check 为 ok。native 后台与 Web PIKG 同步部署，保留 App DID 和现有实例、照片 ID、预览缓存。未改动原照片。BuckyOS 原先未运行，按已激活的现有配置启动 node_daemon，没有重装系统。

实际 CLI 的 `app fetch --plan` 只生成 fresh-install 计划，不能覆盖已有 App；升级应使用不带 `--plan` 的 `app install <PIKG>`，已修正 README。升级任务成功、校验 12 项通过；第一次完成后有 staging lease 释放过期警告，不影响部署结果，记录留在 `.local/favorites-upgrade.log`。不把任务成功单独当成浏览器验收：另外比对部署与源码、核对网关内容和鉴权，并由用户确认日常浏览器显示新版且能浏览真实照片。

自动化浏览器已验证 native 入口的新页面与登录提示；该浏览器没有 owner 会话，未在真实账号下自动新增收藏。真实索引性能通过只读查询测量；收藏写入、跨页和布局的自动化验证使用隔离夹具。真实手机触摸、弱网、公网下载耗时和全库元数据完成后的最终性能仍未验证。

最终部署核验：12 个运行文件与源码完全一致；本机、HTTPS native 路径和 HTTPS 应用根入口的 HTML 摘要均与源码匹配。149,772 个原索引 ID 全部保留，schema 4，quick_check 为 ok；真实库收藏仍为 0，未加入测试收藏。匿名 status、收藏读取及收藏写入均返回 401。部署回读见忽略的 .local/favorites-deployment-audit.json。测试夹具进程已停止，真实 Luz 与 BuckyOS 保持运行。


## 2026-11-27：0.3.1 HEIC 拼图预览修复

收藏与体验优化已提交 `2a586dd`。真实 HEIC 样本复现了现有预览命令失败：FFmpeg 9.0.2 为 Tile Grid 自动创建复杂滤镜图，Luz 又添加 `-vf scale`，输出报 “Simple and complex filtering cannot be used together for the same stream”。工具本身具有 HEVC 解码能力，没有安装新依赖或改动 BuckyOS 工具包。

`library.py` 对 HEIC/HEIF/AVIF 使用实际完整图像的宽高计算预览尺寸，让 FFmpeg 在拼图后按输出尺寸缩放；普通格式继续使用原路径。`metadata.py` 读取主 Tile Grid 组件和旋转，不再把第一个 512×512 图块作为整图。优先选择 default 主图，避免选到辅助图/缩略图。接口与数据库 schema 仍为 4；内部 `heif_metadata_version` 保证已有 HEIF 尺寸只重新入队一次。照片 ID、来源、收藏和 JPEG/PNG 缓存保留，HEIF 预览缓存单独换版本。主图 EXIF 日期未由 FFprobe 暴露时，继续使用既定日期回退规则。

回归：完整后台 79 项通过，无跳过（真实 FFmpeg、gateway 和 `PHOTO_TEST_HEIC` 样本）；另在真实图库 22,225 张 HEIC 中，按修改时间跨度抽查 12 张，覆盖横竖图、270° 旋转、4032×3024 / 5712×4284 等尺寸，24 份缩略图/大图全部生成，长边分别不超过 480 / 1920，比例检查通过。抽查原图 SHA-256 和 mtime 保持不变。真实 HTTP 用例验证 owner 返回 JPEG，匿名/其他身份仍为 401。样本、诊断日志和测试结果仅留在忽略的 `.local/heic-diagnosis/`、`.local/heic-full-tests.log`，不提交私人照片。

已备份并将 native 后台与 PIKG 同步升级到 0.3.1。安装任务成功，12 项包验证通过；仍出现既有的 staging lease 释放过期警告。运行文件 12 项与源码一致，服务返回 Luz/0.3.1；149,772 个原照片 ID 全部保留，SQLite quick_check 为 ok。首次检查时已有 93 张 HEIC 完成正确尺寸回填，其余继续在后台处理；预览按需生成，无需等待全量完成。匿名 status/收藏读写仍为 401。升级前备份位置由 `.local/latest-runtime-backup.json` 指向。

本轮没有改前端 JS/CSS、BuckyOS CLI/协议/共享类型或系统工具实现；不重复前端回归，BuckyOS 分发 skills 无需修改。已同步本仓库 README、AGENTS、元数据文档和包版本。尚未穷举所有 HEIF/AVIF 编码变体，也未在其他操作系统验证。

参考：[FFmpeg 输出选项](https://ffmpeg.org/ffmpeg.html#Video-Options)、[FFmpeg 的 HEIF Tile Grid 支持](https://ffmpeg.org/pipermail/ffmpeg-cvslog/2024-February/141015.html)。实际修复依据为本机解码器输出和真实样本回归，不依赖仅凭扩展名推断能力。

用户已在实际浏览器回测确认：HEIC 缩略图与大图均正常。
