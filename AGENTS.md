# Luz 开发约定

- Luz 是独立仓库。BuckyOS 是运行时平台和联调对象；不依赖同级 BuckyOS 源码，不修改已安装系统或用户照片来完成普通开发任务。
- 当前版本是 0.8.0，包含多来源、时间轴、相册合集与收藏。保留原图位置，不增加写入、移动或删除原图的接口。
- 来源、索引、扫描与缓存逻辑在 `library.py`，日期规则和 FFprobe 探测在 `metadata.py`，HTTP/鉴权在 `server.py`；旧单来源 SQLite 首次启动时自动备份并迁移，保留照片 ID。移除最后一个来源后不得根据旧启动参数自动重新添加。
- 当前索引为 schema 8（另含相册 manifest 与照片身份的索引缓存），时间与尺寸字段沿用 schema 3；现有 v2 索引迁移前备份，保留照片 ID。文件发现与单工作线程元数据处理分开，HTTP 查询不得同步读取 EXIF；队列状态持久化，原图只读。字段和年月查询约定见 `docs/metadata-index.md`。
- 照片时间轴在 `web/timeline.js`，默认从新到旧；最多保留 12 页数据、6 个页面块，图片并发为 4。索引 revision 改变时不得拼接新旧分页，更新后按照片 ID 定位。接口和性能复现见 `docs/photo-timeline.md`。
- 相册目录层级在 `album_catalog.py`，页面在 `web/albums.js`；只读现有索引，默认折叠明确年份目录，保留事件合集与根目录/年份散片。分页按 revision 固定，照片 direct 筛选必须包含 source；约定与复现见 `docs/albums.md`。
- 相册名称、说明和指定封面正式保存在照片目录 `.album/album.json`，封面照片的持久身份在其所在目录 `.album/items/<UUID>.json`；仅显式保存时写入，不预建全库旁车，不改图片。读写及格式校验在 `album_store.py`，UI 在 `web/album-editor.js`，索引由 `library.py` 同步。保存须携带内容 revision，保留未知字段，路径/链接/版本冲突不得覆盖。设计与阶段状态见 `docs/portable-album-data.md`，v1约定见 `docs/album-manifest.md`。
- 收藏正式数据在 `.album/users/<owner_key>/favorites/<asset_id>.json`，个人身份由 owner/Zone 决定，不把他人收藏自动归给新用户。`portable_favorites.py` 管理指纹绑定、用户记录和渐进迁移；`favorites` 表仅作缓存。v6升级先备份/导出，文件回读确认前保留旧收藏；待迁移数据不得级联清除。写请求必须携带 revision，错误和冲突不得假报成功；见 `docs/portable-favorites.md`。
- 照片标题/说明/平面标签使用 XMP 的 dc:title/description/subject；实现为 `xmp_store.py`、`web/photo-editor.js`。仅打开信息时按需读旁车，保存时建身份并原子写文件，不全库扫描或缓存 XMP。默认完整文件名加 `.xmp`，唯一旧短名旁车复用；多份或共用有歧义时拒绝。保留未知字段、限定属性和其他语言，外部修改须 revision 校验。互通边界和 ExifTool 实测见 `docs/xmp-photo-metadata.md`。
- 0.7.0 的照片/相册详情使用侧栏（手机为底部抽屉），直接编辑、显式保存。页面内草稿按照片ID或来源/相册路径隔离；异步读取和保存必须隔离过期响应。大图“设为封面”只更新当前相册的 cover，不附带未保存文字；同页草稿须推进自身保存后的 revision，仍保留外部冲突检查。
- GPS 通过用户已批准的 ExifTool 读取，入口在 `metadata.py`、`library.py`、`GET api/photo-location/<id>`；schema8 的 `photo_locations` 仅为按需缓存，升级备份v7、不重排全库。共享元数据线程优先处理位置请求，HTTP不运行ExifTool，按文件size/mtime失效，不改变时间轴revision。原图只读；未启用在线服务时保留OpenStreetMap外链。0.8.0的Google/高德城市与静态地图只在打开详情且配置启用后请求，由 `photo_maps.py` / `web/maps.js` 管理；无全库地名扫描。Key只存runtime data/map-settings.json、鉴权读取不返回Key；地址和地图不写SQLite/XMP，只合并同时进行的相同查询。地图通过已鉴权同源端点读取，保持CSP仅本站。配置变更使旧请求和地图ticket失效。工具配置由 `--exiftool` / `LUZ_EXIFTOOL` / PATH 提供，native升级保留配置。
- 同一来源、同一目录内唯一的 `IMG_####` / `IMG_E####` 配对后，仅通过 `visible_photos` 展示编辑版；索引保留所有文件和 ID。AAE 仅记录存在，不执行其调整指令；歧义组不隐藏。收藏同步到配对的两个 ID，逻辑数量仍为一张；详情见 `docs/edited-photos.md`。
- HEIC/HEIF/AVIF 拼图尺寸取主图 stream group，预览由 FFmpeg 完整拼图后使用输出尺寸缩放，不能对其自动复杂滤镜叠加 `-vf`；升级一次性重排旧 HEIF 元数据，缓存版本只更新 HEIF。真实只读测试样本通过 `PHOTO_TEST_HEIC` 指定。
- Web 源码在 `web/`，Python 后台与 Windows 启动/安装脚本在根目录，AppDoc/PIKG 输入在 `dapp_meta/`。保持脚本相对路径可独立工作。
- `dapp_meta/app.json` 是应用身份与发行版本的依据。发布时同步 `pyproject.toml` 与 `dapp_meta/pikg.json`；资源查询参数仅在对应资源变化时更新。Git 仓库名 Luz 不改变现有 `photo-album` 包名、DID 或路由。
- Python 3.12+，仅标准库；前端无包依赖。新增依赖先确认。GitHub Git 源码依赖显式指定 `main` 分支。
- 本机路径、账号运行配置、会话、日志、索引和预览缓存放在忽略的 `.local/` 或已安装运行目录；示例使用占位值。不要提交 `dapp_dist/`、原照片或私人联调备份。
- `container/` 是独立 script PIKG 试验入口与打包脚本；正式部署仍为 native。Windows 挂载验收阻塞见 `container/VALIDATION.md`，不得用直接 WSLC 测试冒充平台安装通过。
- 后台是 Windows 用户进程，目录与只读检查由应用执行，不宣称具有操作系统沙箱或 BuckyOS 目录授权隔离。
- 修改协议/鉴权/安装步骤时检查 README 与 BUCKYOS_TEST_NOTES；BuckyOS 系统问题在上游修复，不复制系统源码到本仓库。
- 验证使用临时图片和测试身份；FFmpeg 与 gateway 用 `PHOTO_TEST_FFMPEG` / `PHOTO_TEST_GATEWAY` 显式指定，或从 PATH 查找。缺工具时测试会跳过，必须如实报告。

在仓库根目录执行：

```powershell
python -m unittest -v test_server test_gateway test_sources test_container test_metadata test_timeline test_albums test_favorites test_heif test_edits test_album_metadata test_portable_favorites test_xmp test_location test_maps
node --check web/app.js
node --check web/timeline.js
node --check web/albums.js
node --check web/album-editor.js
node --check web/favorites.js
node --check web/photo-editor.js
node --test test_session.mjs test_source_ui.mjs test_timeline.mjs test_albums.mjs test_favorites.mjs test_album_editor.mjs test_photo_editor.mjs test_maps.mjs
buckyos pikg build ./dapp_meta
buckyos pikg pack ./dapp_dist
```

打包不等于安装。需要更新运行中的后台、网关或 App 时，按用户任务范围单独操作；不要把安装和重启加入普通测试命令。
