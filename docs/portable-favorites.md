# 可携带收藏 v1

Luz 0.5.0 实现可携带数据设计的第二阶段。照片身份、版本关系和收藏随照片目录保存，原图字节保持不变。SQLite schema 7 为查询缓存及旧收藏迁移账本；新收藏不再仅存于应用数据库。照片 XMP 标题、说明和标签已由 0.6.0 实现，见 [XMP 照片信息](xmp-photo-metadata.md)。

## 文件与用户身份

```text
相册/
  IMG_9281.HEIC
  IMG_E9281.HEIC
  .album/
    album.json
    items/<asset_id>.json
    users/<owner_key>/favorites/<asset_id>.json
```

每个逻辑照片一个 UUID，原版/编辑版共享身份。收藏按用户、按逻辑照片保存为小 JSON 文件，不重写整库大文件；取消收藏保留 `favorite: false` 记录，不删除身份，不抹掉其他应用字段。没有封面/收藏等持久整理信息的照片不批量创建旁车。

```json
{
  "schema_version": 1,
  "asset_id": "12345678-1234-4234-8234-123456789abc",
  "owner": {"kind": "buckyos", "user_id": "alice", "zone": "example.test"},
  "favorite": true,
  "created_at": "2026-11-27T12:00:00Z",
  "updated_at": "2026-11-27T12:00:00Z"
}
```

`owner_key` 是 owner 对象的规范 JSON 的 UTF-8 SHA-256：对象键按字典序、无空格、不转义 Unicode。Zone 域名小写、去掉末尾点。这里的 owner 是本格式的身份描述，不是自创 DID，也不是访问凭据；实际读写仍由服务的 BuckyOS owner 鉴权。没有 Zone 的本机测试使用 `kind: local`、空 zone，正式 native/container 入口都传入配置的真实 owner 和 Zone。

不同用户的文件互不覆盖；当前 Luz 只导入配置 owner 对应的记录。相同用户和 Zone 在新目录、新索引或其他设备上可恢复。更换用户、Zone 域名或将其他用户收藏归给自己，需要后续显式身份映射，当前不自动认领。已有索引绑定的用户改变时拒绝启动，避免把旧数据库收藏归属给另一个人。

结构见 [favorite-v1.schema.json](schemas/favorite-v1.schema.json)。收藏文件上限256 KiB；只接受已支持版本、布尔状态、有效 UUID、带时区且可表示为64位纳秒的时间。读取保留未知字段，拒绝重复键；owner 字段位置及文件名必须与记录一致。`created_at` 是首次收藏记录的时间；取消/重设只更新 `updated_at`。迁移保存旧收藏时间，字符串精度为微秒。收藏不是星级评分，不写 `xmp:Rating`。

## 身份与版本核验

身份记录继续使用 `.album/items/<UUID>.json` 的 `files` / `preferred_file`，文件条目保存文件名、大小、SHA-256。创建身份或显式修改收藏时只读取相关照片计算指纹，不修改图片。选择相册封面与收藏复用同一身份实现。

扫描只核验已有身份记录引用的文件；文件大小/mtime 未变时复用已验证的缓存。文件同目录改名时，在该目录内按大小筛选并计算候选指纹；必须唯一匹配，重复候选不自动猜测。不按名称或大小把已替换的陌生内容认成原收藏。两个有持久记录的资产竞争同一物理文件时报告冲突，不合并身份。

明确的 IMG_#### / IMG_E#### 配对继续遵循现有无歧义规则。扫描发现已整理照片新增编辑版时，在验证原身份后更新已有版本记录，保留未知字段；不为无整理信息的全库照片创建身份。此维护需要目录可写，失败报告问题并保留已有文件。只要对应版本信息已经保存，原版或编辑版移除后，剩余版本仍能恢复收藏。若旧收藏迁移时原版已消失而已配对的编辑版仍在，则以可验证的编辑版完成迁移。

边界：支持整目录连同 `.album` 复制/移动，以及同目录单文件改名。跨目录只移动照片、遗留原旁车的自动全库搜索尚未实现。相同大小且刻意保留 mtime 的原地内容替换可能命中指纹缓存；当前不提供持续完整性审计。重复副本使用作用域和路径消歧，不把 UUID 当成全库唯一物理位置。

## 旧收藏迁移与恢复

1. schema 6 升级前使用 SQLite backup 保存 `library-v6-backup.sqlite`。旧版跨阶段升级沿用对应版本备份。
2. 把所有旧收藏及其来源、路径、大小、mtime、创建时间记录到独立 `favorite_migration` 账本。该表没有照片/来源级联删除关系。
3. 首次迁移前原子保存并回读核对 `favorites-v6-export.json`，保留原始快照；已有导出与账本不一致时停止迁移，不能重写导出掩盖冲突。
4. 每次来源扫描前逐条迁移，应用界面仍可查询原缓存。先核对旧照片位置和文件状态，写身份及收藏 JSON，再回读验证，成功后标记该逻辑照片对应的旧记录完成，刷新缓存。
5. 文件写入失败、磁盘离线、原照片变化或元数据损坏时保留旧收藏。扫描不得级联删掉待迁移照片；有待迁移记录的来源暂不允许移除。设置页展示待迁移数量和问题，可“重试迁移与检查”。

迁移中途退出可再次运行：文件已保存、账本尚未标记时，重试复用身份并回读已有收藏，不重复创建。文件成功但索引失败要明确提示“已保存到目录”；重读可恢复缓存。旧 JSON 导出和数据库备份不自动删除。

如果目录中已经明确取消收藏，而旧数据库仍为收藏，自动迁移报告冲突，保留两边证据，不把旧值写回覆盖。用户在照片中重新读取并明确选择收藏/取消后完成该条迁移。移除成功的来源只清索引，保留所有 `.album` 用户文件；重新添加后可恢复。

备份或分享照片目录时必须包含 `.album`；个人收藏在 `users` 子目录，可以按用户排除。原图只读、旁车可写是不同能力；目录只读时可以浏览已有收藏，不能静默把新收藏降级存到 Luz 私有库。

## API 与缓存

- `GET /photo-album/api/favorites/<photo_id>` 返回原有状态/计数及 `asset_id`、`revision`、`warning`。revision 为收藏文件原始字节 SHA-256，尚无记录为 `missing`。
- `POST` 同一路径要求 `{"favorite":true,"revision":"上次读取值"}`。冲突409，保留当前显示状态并提供“重新读取收藏”，不自动覆盖；原 owner/同源/JSON 校验继续生效。
- `POST /photo-album/api/favorites/migrate`，空 JSON `{}`：安排来源检查和待迁移收藏重试，返回202；同样需要 owner 身份与同源保护。
- status 增加 `favorite_migration`：`total` / `pending` / `failed` 按旧数据库记录计数（原版/编辑版可能两条）；`folder_issues`、`issues`、`error` 用于显示问题；`storage: portable-json` 表示新记录保存方式。

SQLite `asset_files` 缓存经过指纹验证的文件绑定；`portable_favorites` 缓存当前用户的 JSON；`favorite_sync` 记录同步问题；`favorites` 是供列表和年月查询的物化缓存。完成迁移后均可由照片和旁车重建，`favorite_migration` 及导出是升级恢复证据。坏旁车保留上次成功缓存并显示警告，成功读取的删除/取消会更新缓存。

照片列表、时间轴、年月及收藏计数仍通过索引查询，不扫描全库旁车。单张收藏状态读取会刷新所在目录的身份/收藏信息；只有已有身份且指纹缓存未命中时需要读图片核验，不读取 EXIF。收藏 revision 与普通照片分页版本继续分开。

所有写入复用 `.album/.write.lock`、内容 revision、同目录临时文件、fsync 和原子替换；仅约束遵守协议的写入者。锁异常遗留时明确报告，不能自动接管。单个 JSON 原子保存不等于多个文件跨文件事务；未引用的身份可以保留，不能误删用户数据。

## 验证与范围

`python -m unittest -v test_portable_favorites test_favorites test_edits test_album_metadata` 验证迁移快照、失败重试、中断恢复、取消冲突、未知字段、用户隔离、原图不变、版本增补、单文件改名、歧义保护、整目录复制与空索引恢复。`node --test test_favorites.mjs test_source_ui.mjs` 验证保存反馈、版本冲突、关闭/重开竞态及页面状态。

示例浏览器验证使用 `python tools/album_metadata_fixture.py`，仅写 `.local/album-metadata-demo`。实际平台部署记录及性能见 [联调记录](../BUCKYOS_TEST_NOTES.md)。新增依赖：无。BuckyOS 系统协议、CLI、共享类型和内置 skills 未改；仅 Luz 自身 API、数据结构、文档与安装清单联动。

容器试验包仍挂载 `/photos` 为只读，不能保存旁车；本阶段不改变其挂载授权或声称容器安装通过。正式 native 部署支持有写权限的照片目录；操作系统沙箱仍由平台后续提供。
