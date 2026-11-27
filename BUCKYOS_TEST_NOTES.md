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


## 2026-11-27 · 0.3.2 原尺寸查看与编辑版识别

- 已提交上一批 HEIC 修复：`50c7c2c`。本批原尺寸查看、编辑版识别另行保留为未提交改动。
- 使用 schema 5 的编辑关联与可见照片视图；原文件 ID 和路径保留，AAE 只记录存在。只合并同来源同目录内唯一的 IMG_#### / IMG_E####，歧义组保留。
- 原图查看留在大图窗口，HEIC 原尺寸 JPEG 转换；显式下载才返回 attachment。收藏同步到原版/编辑版，列表只计一张。
- 完整后端回归：`python -m unittest -v test_server test_gateway test_sources test_container test_metadata test_timeline test_albums test_favorites test_heif test_edits`，FFmpeg/gateway/真实只读 HEIC 均显式配置，87项通过、无跳过。
- 前端 52 项 Node 测试通过，`node --check web/app.js` 通过。IAB 桌面验证原尺寸加载、无跳页、方向键平移；390×844 响应式验证无横向溢出、按钮44px、下一张重置、关闭后恢复图库。合成十万图库此场景只保留60张卡片和60张缓存数据。触摸滑动未在实体手机实测。
- 149,772条真实索引副本迁移：所有原 ID、收藏保留，quick_check / foreign_key_check 通过；2,616个编辑配对，可见147,156张；迁移及校验约8秒。查询三次中位数：首屏118ms、末页703ms、年月385ms、状态314ms、相册热查询11ms；相册冷查询741ms。测试同时运行后台回归，时间仅作本机观察。
- 依赖、BuckyOS协议/CLI和内置skills没有修改；只改Luz自身HTTP与索引，README、开发约定与专属功能文档同步。

- 0.3.2 native 后台与 PIKG 均已升级；PIKG verification 12/12，安装结果 Succeeded。升级前备份代码/配置/SQLite，v4迁移另有自动备份。安装器仍报 staging lease expired 清理警告，回读版本和已发布资源正常；未改BuckyOS源码。
- 部署回读：schema 5、149,772个文件ID全部保留、2,616组配对、147,156张可见照片，quick_check/foreign_key_check通过。用户给出的 IMG_9281 / IMG_E9281 在原目录中只返回编辑版，其他目录的同名图片不受影响。AAE 随后台重扫继续补齐。
- native及公网新查看/下载/列表接口对未登录请求均返回401，发布的app.js与源码逐字节一致。针对用户给出的IMG_E9281.HEIC另跑真实HTTP缩略图/大图/原尺寸回归，原始哈希和修改时间未变。
- 用户已确认原尺寸查看与编辑版去重两项正常；实体手机触控仍未实测，IAB响应式检查已通过。移动端原尺寸截图位于此次会话的visualizations目录，内容为合成图库演示素材。


## 2026-11-27：0.4.0 可携带相册信息第一阶段

设计归档于 `docs/portable-album-data.md`。实现标准相册与合集的名称、说明、自定义封面及恢复自动封面，正式数据位于相册 `.album/album.json`；封面照片身份在其所在目录 `.album/items/<UUID>.json` 按需创建。原图字节与真实目录名不变。保存保留未知字段，核对 revision，使用协调锁和原子替换；错误版本、坏文件、路径/链接边界和冲突明确拒绝。SQLite schema 6 只缓存这部分用户数据，现有收藏仍在数据库，XMP 与收藏迁移尚未交付。

Python 完整回归跑了101项：100通过，1项因测试夹具未复制新模块而报错；修正夹具并补充外部 `cover: null` 用例后，`python -m unittest -v test_metadata.PayloadTests test_album_metadata` 的16项全部通过。没有跳过；真实 FFmpeg、gateway 和只读 HEIC 样本均已配置。Node完整60项通过，包括十万照片布局、保存失败/冲突、重复提交、过期读取和封面分页；脚本语法检查通过。未把修复前整套执行描述为全绿。

可迁移性用临时目录验证：复制原图与旁车到新根目录，空SQLite重新导入，名称、说明、相册UUID和封面恢复，运行时来源/照片ID可不同；合集子目录改名后按持久身份定位，指定图片消失时保留引用并回退自动封面。覆盖未知字段保留、只读保存失败、损坏JSON/未知版本/重复键/非法数值、移除来源不删除旁车、v5迁移备份及原图哈希/mtime不变。显示时不重新哈希全库；外部单文件改名或同路径同大小替换的自动身份重关联尚未实现。

IAB用 `.local/album-metadata-demo` 示例目录验证合集和标准相册编辑、封面跨页/搜索、刷新持久化与恢复自动。桌面、390×844和320×740无横向溢出，手机保存按钮44px；没有写入真实照片目录做测试，示例服务已停止。实体手机触摸与真实账号下的元数据保存仍需用户实际使用确认。

真实149,772条索引副本迁移与校验约3.65秒，所有文件ID、2,616组原版/编辑版关联、收藏保留，可见147,156张；quick_check及foreign_key_check通过。三次查询中位数：首屏88ms、末页632ms、年月403ms、状态340ms、相册14ms；相册冷查询594ms。测量为本机运行中观察值，非冷预览吞吐或全库旁车压力承诺；当时仍有125,238张待补元数据。

升级前备份当前代码、配置及SQLite到忽略的 `.local/runtime-backups/20261127-195142`，首次启动另有 `library-v5-backup.sqlite`。native后台与PIKG同步更新至0.4.0；构建/打包通过，安装任务Succeeded、包校验12/12、回读READY。安装仍出现既有staging lease expired清理警告，已另行核对实际部署成功。

部署回读14个运行文件与源码相同，schema6，149,772个ID及2,616组关联完整，收藏数量保持0；数据库完整性检查通过。当时manifest缓存为0，部署未自动给真实目录创建旁车。native入口、HTTPS native路径和应用根入口的HTML/app.js/album-editor.js与源码逐字节一致；两条后端入口匿名相册元数据读写、status和原尺寸查看共8次均返回401。审计保存在忽略的 `.local/album-deployment-audit.json`，性能在 `.local/album-query-benchmark.json`。

主要入口：`album_store.py`、`library.py`、`album_catalog.py`、`server.py`、`web/album-editor.js`；README、AGENTS、相册文档、JSON Schema、native和试验包清单同步更新。没有新增第三方依赖，没有修改BuckyOS源码、CLI、共享类型或分发skills；系统手册无对应实现变化，无需修改。未提交本批改动。


## 2026-11-27：0.5.0 照片身份与收藏迁移

上一批已提交 `0eded60`（可携带相册信息及原尺寸/编辑版改进）。本批实现第二阶段：`portable_favorites.py` 管理用户收藏 JSON、身份指纹绑定、版本关系维护与旧收藏渐进迁移；`album_store.py` 复用校验、协调锁和原子写入；`library.py` 接入 schema7、扫描、收藏缓存、迁移保护；`server.py` 和 `web/favorites.js` 增加内容 revision。设置页显示收藏保存位置、待迁移记录和问题，提供重试。

旧收藏先数据库备份与 JSON 导出核验，再逐条写目录并回读；成功前保留旧记录。未完成项不被扫描级联删除，也暂不允许移除对应来源。取消收藏保留 false 记录，外部取消与旧值冲突时不自动恢复成收藏。来源删除只清缓存，重新添加或整目录复制到空索引可恢复。原版/编辑版复用 UUID，已整理照片新增明确编辑版时维护已有版本记录；同目录改名通过指纹唯一匹配，重复候选和内容替换不会凭名称直接继承收藏。文件格式、用户/Zone 归属、完整边界见 `docs/portable-favorites.md` 与 `docs/schemas/favorite-v1.schema.json`。

完整后台122项通过，无跳过；真实FFmpeg、gateway及只读HEIC样本已显式配置。覆盖20项新增专项：非空v6导出与迁移、写失败重试、原版消失但编辑版保留、文件已写而账本未完成的中断恢复、导出损坏阻止切换、旧值与false冲突、目录离线、链接拒绝、未知字段与CAS、坏文件保留缓存、用户隔离、目录复制/移除重加、改名与重复候选、新编辑版本、原图哈希和mtime不变。完整回归后补强新导出的回读校验，相关2项再通过，性能演示夹具按需使用实际旁车的新增/取消测试通过。

前端61项测试、app.js/favorites.js语法检查通过。IAB在隔离示例图库验证新增收藏、刷新恢复、取消、外部修改导致409后明确重读，以及手机保存与设置导航；390px检查无横向溢出。外部修改的自定义字段保存后继续保留。演示只写 `.local/album-metadata-demo`，服务已停止。实际手机触摸、跨软件真实互通仍未验证；没有使用真实 owner 会话自动添加测试收藏。

真实索引副本149,772条迁移及完整性校验约3.26秒，保留2,616组版本关联、1份相册manifest、全部原ID和收藏集合。3次查询中位数：首屏109ms、末页587ms、年月332ms、状态290ms、空收藏1.28ms、相册20ms（首次721ms）；仍有121,425张等待照片元数据处理。仅为本机索引查询观察，不代表十万份旁车集中于单目录、全库首次哈希或公网冷预览吞吐。

升级前代码/配置/一致性数据库备份到忽略的 `.local/runtime-backups/20261127-203054`，native首次启动另生成 `library-v6-backup.sqlite`。真实库当时收藏为0，非空迁移和故障恢复使用隔离测试库验证；没有伪造真实收藏用于验收。native后台与Web PIKG同步升级为0.5.0，包验证12/12、任务Succeeded、状态READY。仍有既有staging lease expired清理警告，实际版本与资源回读通过。

部署回读15个运行文件与源码一致；schema7，149,772个物理文件ID、147,156张可见照片、2,616组关联、1份已有相册manifest均保留，已为其封面建立经过指纹验证的绑定。收藏0、迁移待处理0、失败0、目录问题0，数据库quick_check和foreign_key_check通过。native/HTTPS后端/应用根入口的HTML、app.js和favorites.js逐字节匹配；两条后端入口对匿名收藏读取/写入/迁移重试/相册读取共8次均返回401。核验时来源正在例行扫描，不需要等待全库完成才浏览。

审计、性能、测试和安装日志位于忽略的 `.local/portable-*`。没有新第三方依赖；没有改BuckyOS源码、系统协议、CLI、共享类型或分发skills，系统手册不受影响。Luz文档、schema、安装器和容器试验包清单已同步；容器试验仍为只读挂载，未声称该模式可写旁车。第二阶段本批尚未提交，留待审阅。


## 2026-11-27：0.6.0 XMP 照片信息与互通

上一批已提交 `ceefccd`（可携带收藏与迁移）。本批新增 `xmp_store.py` 和 `web/photo-editor.js`：大图页“照片信息”/I 编辑标题、说明、平面标签；写标准 dc 字段到图片旁 XMP，保存时复用或按需创建已有照片身份。原图不变，个人收藏与共享说明分离，当前图片版本独立保存。格式、字段映射、文件命名、冲突处理、读写限制与复现见 `docs/xmp-photo-metadata.md`。

本轮保留 SQLite schema7，没有 XMP 全库扫描或搜索缓存，不增加照片列表/时间轴的旁车 I/O。读取既有完整名/唯一短名旁车，多份或共用歧义返回409；未知字段、多语言、命名空间、注释、PI、CDATA和属性中的特殊空白保留。受管字段结构不支持、重复键、DTD/实体、过深/过大XML拒绝覆盖。UTF-8重新序列化并非逐字节保留原XML排版。先文件保存再回读，原子替换前后处理外部修改；读取失败/写权限不足明确报错，不写私有数据库代替成功。

后台完整143项全部通过、无跳过（331秒），包括真实FFmpeg、gateway、只读HEIC与ExifTool；前端最终70项全部通过，app.js/photo-editor.js语法检查通过。新增20项XMP/HTTP/身份测试与1项真实ExifTool往返，9项前端状态测试。覆盖未知字段和语言保留、中文/emoji/换行、含逗号标签、命名歧义、锁/只读/写入中冲突、路径链接、XML防护、限定标签删除保护、目录复制到空索引、原版/编辑版身份及原图哈希/mtime不变。测试文件在 `test_xmp.py`、`test_photo_editor.mjs`，日志在忽略的 `.local/xmp-full-tests.log`、`.local/xmp-node-tests.log`。

实际独立工具为 ExifTool 13.55（作者CPAN包，SHA-256已核对，使用已有Perl，仅解压在临时目录）。ExifTool创建旁车→Luz读改→ExifTool回读→ExifTool再次写→Luz旧revision冲突的双向流程通过；标题/说明/标签正确，法文标题、评分和Camera Raw曝光字段保留。官网SourceForge的下载端返回HTML，未执行那些下载内容，最终使用作者CPAN发布包。不将这项验证描述为digiKam或Lightroom图形界面流程已通过。

IAB使用隔离示例图库验证保存、重开恢复、I快捷键、Esc返回、外部ExifTool编辑产生409并保留草稿、主动重读再保存；桌面与390×844均可使用，移动端工具栏和表单没有横向溢出。修正弹窗加载时焦点导致滚到底部的问题，桌面说明/标签并排、窄屏纵向；控制台无JS错误。截图保存在本会话visualizations目录，展示的是示例照片。没有在真实用户照片目录写测试XMP，未做实体手机触控或真实owner会话的保存操作。

真实数据库备份共149,772个物理文件、147,156张可见照片；三次只读查询中位数首屏89ms、末页819ms、年月352ms、状态369ms、相册11ms（首次673ms）。本机当前运行负载下的观察值，不是公网/冷预览吞吐承诺。实际HEIC所在目录按需读XMP中位数1.57ms（该样本尚无旁车），没有给真实目录预建数据。

升级前备份到忽略的 `.local/runtime-backups/20261127-210110`。native后台与Web PIKG同步更新为0.6.0，构建/打包校验通过，安装任务Succeeded、包校验12/12、状态READY。CLI打印staging lease释放警告（handle仍被active task引用），实际安装状态、包版本和网页资源另行回读成功；没有更改BuckyOS源码或系统配置来规避此警告。

部署审计17个运行文件与源码一致；schema7，照片ID、2,616组关联、已有相册manifest与收藏集合均保留（真实收藏仍为0，1份相册manifest和1条身份绑定）。quick_check/foreign_key_check通过，收藏迁移待处理/失败/目录问题均0。native、HTTPS后端路径与应用根入口的HTML/app.js/photo-editor.js/style.css一致；两条后端入口的XMP读写、收藏读取、status共8次匿名请求均返回401。审计为 `.local/xmp-deployment-audit.json`，性能和安装记录为 `.local/xmp-*`。

README、AGENTS、设计状态与XMP协议说明、native安装器、容器试验包清单联动更新。无新运行依赖，无BuckyOS协议/SDK/CLI/共享类型或分发skills修改，系统手册不受影响；容器试验仍只读挂载，未声称其可写XMP。第三阶段本批改动保留未提交，供审阅；第四阶段完整迁移验收仍待推进。


## 2026-11-27：0.7.0 内容布局与详情侧栏

此前 XMP 批次已提交为 `6cbb960`。本批改动集中在 `web/app.js`、`web/album-editor.js`、`web/photo-editor.js`、HTML/CSS 与相册页面联动：相册/合集保留标题、图片和顶部操作栏，搜索排序折叠到筛选；目录、数量和来源状态移到详情。照片与相册可在详情侧栏直接编辑并显式保存。大图“设为封面”只作用于当前相册或合集，仅提交 cover，保留未保存文字并推进同一基线的本页草稿。PC 右侧显示，手机底部抽屉；I 切换、Esc 优先收起、/ 展开搜索，输入文字时不触发照片快捷键。未保存草稿只在当前页面内存保留，网页刷新会丢失。

没有改变 JSON/XMP 格式、HTTP 协议、SQLite schema7、鉴权或原图只读边界。没有新增运行依赖；详细相机参数/GPS 尚未采集。README、AGENTS、相册 manifest 与 XMP 文档同步。BuckyOS CLI、SDK、协议、内置 skills 没有变更，因此系统手册无需更新；容器试验的只读限制不变。

验证：`node --test test_session.mjs test_source_ui.mjs test_timeline.mjs test_albums.mjs test_favorites.mjs test_album_editor.mjs test_photo_editor.mjs` 全部80项通过，含十万张照片布局/分页缓存边界、草稿切换恢复、保存中关闭/重开、迟到响应隔离、外部revision冲突和快捷封面作用范围。所有 `web/*.js` 语法检查及 `git diff --check` 通过。`python -m unittest -v test_album_metadata test_xmp test_metadata.PayloadTests` 的37项全部通过、无跳过，含真实 ExifTool 双向互通；本次没有重复全套后台/网关/HEIC测试，因为除版本响应头外未改后台实现。

IAB在隔离的83张示例图库中验证标准相册/合集、直接保存说明与标题、封面回到卡片后刷新、相册草稿与快捷封面同时使用、照片草稿前后切换恢复、网页刷新后从旁车回读、I/Esc与/、筛选展开、内容更新后保留位置，以及全库浏览不显示相册封面按钮。1280×720、390×844和320×740检查通过；修正窄屏合集按钮溢出，控制台无JS错误。截图保存于本会话visualizations目录，均为示例照片。未在真实用户照片目录写测试说明，未做实体手机触控或真实owner会话的保存验证。

native后台与Web PIKG均升级到0.7.0，构建/打包验证通过、安装任务Succeeded、包校验12/12。CLI仍打印staging lease expired清理警告；首次状态读到旧静态证据尚未就绪，稍后回读0.7.0、READY、1个就绪实例，并核对公网内容成功，没有改BuckyOS系统代码来规避。

升级前备份：`H:\work\Luz\.local\runtime-backups\20261127-212809`。17个运行文件与源码逐字节一致，三个本机/公网入口的HTML及本次变更JS/CSS相同。schema7，149,772个物理文件、147,156张可见照片、2,616组编辑关联保留；已有1份manifest、1条身份绑定、收藏集合不变（真实收藏仍为0）。quick_check/foreign_key_check通过，收藏迁移待处理/失败/目录问题均为0；8次匿名接口检查均为401。审计与安装记录在忽略的 `.local/layout-*`，测试服务已停止。本布局批次保留未提交。


## 2026-11-27：0.7.1 紧凑详情与按需 GPS

上一批页面布局、详情侧栏与快捷封面已提交 `70f93cd`。本批将照片说明/标签及相册说明默认压缩为一行，编辑时展开，保留较小的显式“保存”按钮，没有改为失焦自动保存。编辑区在焦点离开整张表单时收起，避免点击保存过程中按钮移位。照片顶部操作按钮与下载链接统一高度、垂直居中；手机继续使用可横向滚动的工具栏和底部详情抽屉。

用户明确批准引入 ExifTool 后，将它接入正式 GPS 读取：已有 FFprobe 对真实 HEIC 没有返回位置，ExifTool 13.55 可正确读取。工具来自官网指向的 SourceForge Windows 64 位发行包，完整目录安装于 native runtime 的 tools/exiftool-13.55，保留 exiftool_files。下载包自行计算的 SHA-256 为 `9fadaf5221dcb07a5d018e21c8529e257917d2fad1fdfc8e64855c4fb73293df`，这是下载产物记录，不宣称与发布方校验值比对。应用使用禁用个人配置的只读参数；原图不写入。安装器接受 --exiftool 并在后续升级保留配置，启动支持 LUZ_EXIFTOOL/PATH；Web PIKG 与容器试验包不捆绑此工具。

新增带 owner 鉴权的 api/photo-location/<id> 和 schema8 photo_locations 缓存。仅打开照片详情时排队，共享元数据线程在当前照片处理结束后优先读取位置；HTTP 不同步运行 ExifTool，不重扫全库，不推进时间轴 revision。size/mtime 变化使缓存失效，失败支持显式重试，切换照片忽略旧响应。GPS 来自当前物理文件内嵌数据，不继承原版位置，不合并 XMP GPS。坐标显示在详情，OpenStreetMap 仅作为用户点击的外链，不加载瓦片、自动查询城市或引入地图 SDK/API key；坐标不会在浏览详情时自动发给地图服务。

前端完整85项测试通过、无跳过，全部 web/*.js 语法和 git diff --check 通过。后台完整154项运行422秒，153项通过，收藏只读边界用例遇到一次 Windows ConnectionResetError；随后单独重跑 test_favorites 的8项均通过，没有修改该旧接口或掩盖失败，不把完整执行描述为全绿。GPS专项11项使用正式 Windows ExifTool 全部通过；完整回归的 XMP 互通与 GPS 真实 JPEG 用例使用作者 Perl 版通过，FFmpeg、gateway和真实HEIC样本均配置、无跳过。GPS测试覆盖合法范围/零坐标/datum、缓存与失效、读取期间文件变化、v7备份迁移、移除来源、鉴权、后台优先级和原图哈希/mtime不变。

真实 IMG_9281.HEIC 与 IMG_E9281.HEIC 的 GPS 都读出并与独立 ExifTool 调用一致，两个原文件的 SHA-256 和修改时间保持不变。记录不包含具体私人坐标。IAB 隔离示例图库使用合成 GPS，验证坐标/外链、无GPS状态、切图清理、XMP保存回读及单次点击保存；1280×720 与390×844布局检查通过，手机没有页面横向溢出，编辑控件默认40px，桌面默认35px，顶部操作高度42px且对齐。控制台无JS错误，未访问任何真实位置地图外链，未给真实照片写测试XMP。截图在本会话visualizations目录。实体手机触控和已登录真实owner浏览器的GPS显示留待日常使用确认。

升级前运行文件/配置/一致性数据库备份到忽略的 `.local/runtime-backups/20261127-221435`；schema8首次启动另生成 library-v7-backup.sqlite。native和Web PIKG均升级0.7.1，包验证12/12、安装Succeeded、回读READY及1个就绪实例。CLI仍有既有 staging lease expired 清理警告，实际版本与公网资源独立核验成功，未修改BuckyOS来规避。17个运行文件与源码一致，native、HTTPS后端路径和应用根路径的HTML/JS/CSS逐字节一致。

部署审计：149,772个物理文件ID、147,156张可见照片、2,616组编辑关联、已有相册manifest及收藏集合保留；审计时2份manifest、2条身份绑定、收藏0。quick_check/foreign_key_check通过，收藏迁移待处理/失败/目录问题均0。GPS缓存0行，没有为全库排队；10次匿名读写/位置访问检查均返回401。真实HEIC目录XMP读取中位数1.58ms，仅是本机按需读取观察。审计、依赖来源、测试与安装记录在忽略的 `.local/gps-*`，演示服务已停止。

主要入口为 metadata.py、library.py、server.py、web/photo-editor.js、web/app.js、HTML/CSS及native启动安装脚本；README、AGENTS、索引/XMP说明和容器验证边界同步更新。新增的是用户批准的外部元数据工具，没有新增Python/npm库，也没有改JSON/XMP持久格式。没有修改BuckyOS源码、系统协议、SDK、CLI或分发skills；系统手册没有对应实现变化，无需修改。本批0.7.1改动保留未提交。


## 2026-11-27：0.8.0 按详情查询城市与小地图

按用户确认实现第一版：只有打开有GPS的照片详情且启用地图服务后才查询。新增photo_maps.py、web/maps.js，设置页支持Google Maps/高德、API Key、查询开关、小地图开关、清除Key；用户选择Google作为真实海外照片验证的服务。Google走Geocoding API与Maps Static API，高德先官方GPS转换，再逆地理编码/静态地图；未接入百度或Google Embed。城市/地图来自同一所选供应商，不自动按国家切换。

地图与城市查询由native后台执行，Key仅存data/map-settings.json，不回传配置接口、网页或错误信息，不随PIKG发行。默认未启用，不保存全库供应商地址。只合并同时进行的同坐标JSON请求，重开详情可能再次计费；地图以鉴权同源图片返回，180秒一次性ticket绑定照片及设置，配置修改/原图变化会失效。固定HTTPS供应商端点、无跳转、响应大小/类型限制、并发2、3次/秒和60次/分钟，保持CSP仅本站。供应商内容不写SQLite/XMP或磁盘缓存，保留来源标识；原图只读、schema8保持不变。后台错误和配额问题不阻止照片或XMP使用，手动重试，不自动循环调用。

验证：相关后端48项全部通过、无跳过，命令为python -m unittest -v test_maps test_server test_gateway test_sources test_container test_location test_metadata.PayloadTests；FFmpeg/gateway/正式ExifTool显式配置。新地图12项覆盖Key隐私和CAS、禁用/pending无网络、Google地名解析与高德直辖市/坐标转换、城市失败仍可请求地图、地址不落盘、ticket绑定/失效/单次使用、权限/Origin/HEAD、错误脱敏和限流、同坐标并发合并。全套前端91项全部通过，包括6项地图状态用例、既有十万照片布局/分页回归。所有web脚本语法和git diff --check通过。本次未重复不受影响的全套照片/旁车后台测试。

IAB在隔离示例图库验证保存设置、留空Key不回传、启用和清除、桌面照片详情的地名与地图、390px手机详情和设置无页面横向溢出。模拟供应商日志证明：配置保存、照片墙和仅大图阶段0请求，打开详情后恰好1次城市+1次静态图请求。没有测试时发送真实GPS给外部服务。城市明确标注“模拟数据”，地图为测试图形，不能当作Google真实地图验收；截图在本会话visualizations目录。控制台无JS错误，测试服务停止。

宿主机用不含Key/坐标的请求连通maps.googleapis.com，收到预期400 JSON，证明DNS/TLS/网络可达，不代表账号权限或计费已通过。用户已被引导在已部署设置页自行填Key，需启用Geocoding API、Maps Static API及结算；截至本条记录，真实Google Key与成功返回尚未验证，高德也未做真实账号验证。实体手机触控与容器真实网络未实测。

已升级native与Web PIKG至0.8.0，构建/打包通过、安装Succeeded、包校验12/12、回读READY和1个就绪实例。既有staging lease expired清理警告仍出现，版本与公网内容独立核验成功。升级前备份为忽略的.local/runtime-backups/20261127-224826；升级未传--exiftool仍保留原工具配置。19个运行文件与源码一致，native/HTTPS后端/应用根入口的HTML及JS/CSS一致。

真实库保持149,772个物理文件ID、147,156张可见照片、2,616组编辑关联、2份manifest、2条身份绑定和原收藏集合（0）；GPS缓存已有3条，无全库在线查询。quick_check/foreign_key_check通过，收藏迁移待处理/失败/目录问题均0。18次匿名检查均401，包含地图设置读写、城市与地图图片。记录位于忽略的.local/maps-*。

README、AGENTS、地图API说明、GPS索引文档、native与容器载荷清单同步。没有引入新的Python/npm/地图SDK依赖，没有修改BuckyOS源码、协议、SDK、系统CLI或内置skills，系统手册无对应实现变化。0.7.1与本批0.8.0改动仍未提交，未替用户创建Google账号、开通结算或接受服务协议。
