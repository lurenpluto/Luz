# 相册 manifest v1

0.4.0 实现可携带数据设计的第一阶段：名称、说明和封面。原图只读，旁车仅在用户明确保存时按需写入。0.5.0 已实现可携带收藏与指纹绑定，见 [可携带收藏](portable-favorites.md)；0.6.0 已实现 [XMP 照片信息](xmp-photo-metadata.md)。

## 0.7.0 页面入口

相册和合集顶部“详细信息”展开侧栏，直接修改名称、说明，选择或恢复自动封面；显式保存后仍停留在详情栏。内容页聚焦标题与照片。大图顶部“设为封面”作用于当前浏览的相册/合集，子目录照片也可以作为合集封面；全部照片/收藏等没有明确相册上下文时不显示。

快捷操作先读取当前 manifest revision，只发送 cover_photo_id，不同时写入尚未保存的说明。若当前页面已有同 revision 的文字草稿，封面成功后推进它的基线 revision；外部修改仍按冲突处理。草稿只在本页面内存中保留，刷新或关闭网页会丢失未保存修改。

## 布局与字段

每个目录相册可有 `.album/album.json`。JSON 为 UTF-8，读取接受 BOM，单文件最多256 KiB。机器可读格式见 [album-v1.schema.json](schemas/album-v1.schema.json)。

| 字段 | v1 含义 |
| --- | --- |
| schema_version | 整数1，未知版本禁止改写 |
| album_id | 小写带连字符UUID；不依赖来源ID、绝对路径或数据库 |
| title | 可选显示名称，最多120字符；缺省用文件夹名称 |
| description | 可选多行说明，最多4000字符 |
| cover | 可选对象：asset_id、path_hint、variant |
| cover.asset_id | 逻辑照片的持久UUID |
| cover.path_hint | 相对于相册目录的照片路径，使用 `/`；不得包含盘符、绝对路径、`.`、`..`、空片段或 `.album` |
| cover.variant | 当前为 preferred，优先展示编辑版；未来固定版本需明确扩展协议 |

字段以外的信息原样保留。JSON重复键和非标准数值（NaN、Infinity）视为错误。外部文件中的 cover: null 也表示自动封面。机器可读 schema 描述结构；路径边界、版本文件名唯一性和 preferred_file 引用还须按本文做语义校验。清空名称/说明移除相应覆盖；恢复自动封面移除 cover，保留其他字段和照片身份记录。普通目录成员、年份层级、照片数量、自动封面不写入 manifest。

## 照片身份与封面

封面身份保存在照片所在目录 `.album/items/<asset_id>.json`，不是合集根目录。格式见 [asset-v1.schema.json](schemas/asset-v1.schema.json)。包含 schema_version、asset_id、files 和 preferred_file；files 每项有文件名 path、size、sha256。首次选择封面时只对所需文件计算 SHA-256，同时检查读前读后文件大小/修改时间一致；不预先哈希整库。原版/编辑版已明确配对时记录两者。

同一个照片记录可被多个相册封面引用。相册通过来源范围、UUID和相对路径解析引用；优先路径提示，路径变化时仅在当前相册子树有唯一身份候选时重定位。重复UUID且无法唯一定位时显示缺失，不擅自合并。0.5.0 使用经过 SHA-256 核验的文件绑定，支持已有身份的同目录文件改名；大小/mtime未变时复用核验缓存。不做全库哈希或跨目录遗失旁车搜索；详细版本维护与边界见可携带收藏文档。

指定封面暂不可用时保留引用、显示提示并临时使用自动封面。合集的封面可以来自子相册；合集“本目录照片”这一派生卡片仅在指定图属于本目录时使用它，避免把子目录封面混入直接照片入口。

## 写入协议

`GET /photo-album/api/album-metadata?source=<来源ID>&path=<相对目录>` 返回 title、description、album_id、cover、cover_photo_id、cover_missing、metadata_error 和 revision。revision 是当前 manifest 原始字节的 SHA-256；文件不存在时为 missing。

`POST /photo-album/api/album-metadata` 请求：

```json
{
  "source": "运行时来源ID",
  "path": "2025/旅行相册",
  "revision": "上次读取的revision",
  "changes": {
    "title": "旅行回忆",
    "description": "一段说明",
    "cover_photo_id": "运行时照片ID"
  }
}
```

cover_photo_id 省略表示保留，null 表示恢复自动，字符串表示从当前相册子树选择。运行时ID仅用于API定位，不写入持久JSON。所有修改继续要求owner身份、同源或Bearer请求，原图上传/修改/删除接口仍不可用。

写入者在相关 `.album` 目录按路径顺序取得 `.write.lock` 独占创建锁；重读并核对revision；同目录写临时文件、flush/fsync，然后原子替换。其他遵循此约定的应用必须使用相同的锁和revision；不能阻止不遵守约定的软件在检查后再次覆盖。拒绝 symlink/junction，不将锁超时当作自动接管许可；崩溃遗留锁提示用户确认无写入任务后清理。

照片身份先保存，随后保存相册引用；第二步失败可能留下未被引用的身份记录，不影响原图，不自动删除这些用户数据。相册文件保存后更新SQLite缓存；缓存失败会明确报告文件已保存并要求重新加载。未知字段、未知版本或解析失败不得通过新建文件来覆盖。

## 索引与恢复

schema 7 的 album_manifests 与 album_assets 均为缓存，来源移除时只清除缓存；已有照片ID、收藏和编辑关联保留。v5升级前用SQLite backup生成 library-v5-backup.sqlite。扫描跳过 `.album` 的照片枚举，并在每个相册目录完成时读取旁车；完整扫描确认消失的目录后清理相应缓存。读取单个相册信息和保存后也刷新该目录元数据，无需等待全库扫描。

仅扫描发现无元数据的目录不会创建 `.album`。坏或暂不可读的元数据保留最后成功缓存并标记错误，编辑界面禁止覆盖。整体移动照片和旁车后，新来源、新数据库可恢复相册字段和封面；同目录单文件改名和个人收藏迁移由0.5.0补齐，跨目录独立文件重关联及独立元数据目录仍属后续工作。

## 验证入口

- `python -m unittest -v test_album_metadata`：原图哈希/修改时间不变、未知字段、冲突、坏版本、只读失败、目录链接、跨来源/相册封面拒绝、移除来源保留旁车、v5备份、复制到新位置后空索引恢复、子目录改名与封面缺失。
- `node --test test_album_editor.mjs test_albums.mjs test_source_ui.mjs`：保存失败、重复提交、关闭后的响应、过期读取、封面分页与恢复自动。
- `python tools/album_metadata_fixture.py`：只写本仓库 `.local/album-metadata-demo` 的示例目录；本机47839端口，无真实照片。

平台系统权限、BuckyOS协议和内置skills均未变更；native安装器与容器试验包仅同步新模块文件清单。新增依赖：无。
