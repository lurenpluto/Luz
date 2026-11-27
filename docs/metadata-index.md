# 时间与尺寸索引

本轮实现 native 后台的照片时间、显示尺寸和年月查询，供后续接入照片时间轴。正式页面默认显示虚拟时间轴，大图信息显示日期来源和尺寸，设置页显示元数据处理状态。连续加载、年月定位与照片锚点约定见 [照片时间轴](photo-timeline.md)。设计原型仍为独立示例。

## 日期规则

1. 读取 EXIF 的 `DateTimeOriginal`，保留有效的亚秒与 `OffsetTimeOriginal`。
2. 缺失或无效时，从文件名识别完整日期，以及明确提供的时分秒。
3. 再从最近的相册目录名识别完整日期，向上查找至来源根目录为止。
4. 最后使用文件修改时间，按宿主机本地时区展示。

接受如 `IMG_20250108_234512.jpg`、`2025.01.08.周三.公园`、`2025-1-8`、`2025年1月8日`；校验真实日历日期，忽略仅有年份或年月的目录，不从更长的数字串截取日期。不把 EXIF 编辑时间或数字化时间当成拍摄时间。只有日期时不补造零点时分秒。

时间轴按照片自身的日历日期与本地拍摄时间组织；带偏移的 EXIF 原值另行保留，不把跨时区拍摄的午夜换算到前一天。没有时区时不推测时区。当天有明确时间的照片排在只有日期的照片之前；相同排序值以照片 ID 稳定排序。

## 渐进处理

文件发现线程只读取目录项与文件属性，立即计算文件名/目录名/修改时间的初始日期。首张照片立即提交，随后每 200 项或约 250 ms 提交一次；HTTP 不等待整个目录遍历完成。

一个独立后台线程按来源轮流处理，每次最多取 16 条待处理记录，读取每张图片的首帧元数据。每 4 张或约 500 ms 写回一批。数据库只在取任务、写结果时短暂使用事务，图片探测不持有数据库写锁或来源管理锁。

复用配置的 FFmpeg 同目录中的 FFprobe。探测限制单解码线程、8 秒超时、单次分配上限 128 MiB；Windows 使用后台优先级与隐藏进程。取消时终止当前探测。工具参数语义见 [FFprobe 官方说明](https://ffmpeg.org/ffprobe.html)。

`pending` 记录本身是持久队列。中途关闭后继续处理未完成记录；成功且尺寸/修改时间未变化的文件不会再次探测。失败记录在“检查更新”或定时扫描时重试。来源离线保留队列与索引，重连扫描后继续。移除来源会删除关联记录，正在处理的结果不能重新插入来源。

探测前后核对文件大小和修改时间；提交时再次匹配索引中的文件版本。文件在探测过程中变化时丢弃未确认的元数据，避免旧结果覆盖新的索引。这里使用文件属性判断变化，不计算全库内容哈希。

## 照片字段

`GET /photo-album/api/photos` 保留现有照片字段，并增加：

| 字段 | 含义 |
| --- | --- |
| `photo_date` | 用于日期分组的 `YYYY-MM-DD`。 |
| `timeline_at` | 本地日历排序值；有时间时为 ISO 日期时间，仅日期时为 `YYYY-MM-DD`。 |
| `date_source` | `exif`、`filename`、`folder`、`mtime`。 |
| `date_precision` | `second` 表示有明确时间（可能含亚秒），`day` 表示仅日期。 |
| `captured_at` | 有效 EXIF 拍摄时间的 ISO 值，含原有偏移；没有拍摄时间则为 `null`。 |
| `width`、`height` | 根据旋转信息修正后的显示像素尺寸；未知为 `null`。 |
| `rotation` | 解码器报告的旋转角度归一化至 0–359，未知为 `null`。 |
| `aspect_ratio` | 显示宽 / 显示高，未知为 `null`，不能当成正方形。 |
| `metadata_state` | `pending`、`ready`、`error`。`ready` 不代表一定存在 EXIF，可能使用合法的回退日期。 |
| `metadata_error` | 失败时的简短代码，如 `probe_timeout`、`probe_failed`、`probe_unavailable`、`file_changed`；不返回原始工具输出。 |

JPEG、PNG、WebP、GIF、BMP、TIFF、HEIC/HEIF、AVIF 都进入同一队列。实际日期和尺寸能否提取取决于当前 FFprobe 的解码与元数据支持。0.3.1 对 HEIF 容器读取 Tile Grid 主图组件与旋转，避免把 512px 图块计为整图；`heif_metadata_version` 设置确保旧 HEIF 尺寸只重新入队一次，schema 仍为 4，原照片与收藏不变。坏图或未支持的格式保留日期回退值、未知尺寸和失败状态；不推测尺寸，不生成原图副本。

## 按年月查询

```text
GET /photo-album/api/photos?sort=timeline&year=2025&month=1&offset=0
GET /photo-album/api/photos?sort=timeline&year=2025&source=<source_id>
GET /photo-album/api/timeline?source=<source_id>
```

- `photos` 支持可选 `year` 和 `month`，月份必须同时提供年份；无效参数返回 400。
- `sort=timeline` 从新到旧，`timeline_oldest` 从旧到新；现有名称和文件修改时间排序继续可用。
- `source`、`album`、`q` 的含义与现有接口一致，可组合过滤。目录范围要求指定来源。
- 每页最多 60 张，继续使用 `offset` / `next`。按年月过滤使用时间范围索引，无需加载之前所有月份的照片。
- 响应增加 `revision`。后续分页可携带上一页的 `revision`；索引变化时返回 409，客户端重新加载当前筛选范围。默认时间轴保留当前已加载页面，提示更新；用户更新时按可见照片 ID 重新定位，避免静默回到第一页或混合不同版本。其他分页排序保留原有行为。
- 查询的总数、照片列表和版本号来自同一数据库读取快照。
- `previous_date` 为当前筛选中上一张照片的日期，首页为 `null`，用于跨页延续同一天而不重复标题。
- `sort=timeline&anchor=<photo_id>` 返回包含指定照片的 60 张一页，`anchor_offset` 为该照片在当前筛选中的精确序号，`offset` 为其所在页起点；不存在或被筛掉时 `anchor_offset=null`，保留传入 offset。定位不跨越 source/album/q/year/month 边界，日期、ID 排序与列表完全一致。

`timeline` 返回月份数组，每项包含：

```json
{
  "month": "2025-01",
  "count": 120,
  "first_date": "2025-01-08",
  "last_date": "2025-01-30",
  "pending": 16,
  "failed": 2
}
```

最外层包含 `items`、`total`、`pending`、`failed`、`partial`、`revision`。月份从新到旧，空月不返回；可按 `year` 缩小范围。`partial` 表示文件发现或元数据回填尚在进行，不代表没有错误；完成后仍需查看 `failed`。元数据完善后照片可能移入其他月份，月份计数与版本号随之变化。

`status` 返回整体 `metadata: {pending, ready, failed}` 和 `indexing`；各来源增加 `metadata_pending`、`metadata_ready`、`metadata_failed`。扫描状态与元数据进度分开报告，不伪造完成百分比。全部来源、单个来源、目录和搜索的数量应按各自作用范围理解。

上述接口仍要求原有 BuckyOS owner 身份；没有新增匿名照片入口或修改原图接口。

## 迁移、交付与验证

时间与尺寸索引曾将 SQLite schema 从 2 升至 3；当前 schema 5 额外保存收藏和编辑版关系（见 [编辑版](edited-photos.md)），日期字段规则不变。迁移前保留 `library-v2-backup.sqlite`，照片 ID、来源和缓存键不变；已有照片先得到修改时间形成的可查询日期，后台再补齐。旧单来源 schema 1 继续使用已有的 v1 备份与迁移入口，随后补充 schema 3。升级后不要用旧后台直接打开新索引，回滚应停止服务并使用升级前备份。

新增的 `metadata.py` 已加入 Windows 安装器与容器试验包的复制清单。正式运行方式仍为 native，本轮未安装或重启已运行的 Luz，也没有构建新的发行 PIKG。

2026-11-27 验证：

- 45 项 Python 测试通过，无跳过；22 项 Node 测试通过。
- 日期优先级、非法日期、拍摄时区、旋转尺寸；真实 JPEG EXIF 与 PNG/WebP/GIF/BMP/TIFF 尺寸及原图内容不变。
- 首张照片在扫描未结束时可查询；阻塞元数据读取时 HTTP 列表和年月接口仍响应；重启、离线重连、移除、文件变动竞态、迁移、分页版本变化和 owner 鉴权。
- 临时示例服务中验证待处理 12 张时仍可浏览，之后自动更新为拍摄日期与 600 × 900 显示尺寸，日期排序随之更新；未观察到浏览器脚本错误，临时服务已停止。
- 十万条合成 SQLite 索引的单次本机测量：首页 19.62 ms、指定月份 3.74 ms、年月统计 129.27 ms、状态汇总 61.08 ms。这仅测数据库读取，不包括真实磁盘扫描、图片探测、网络或页面渲染，不能作为真实图库吞吐承诺。

未验证真实私人图库、HEIC/HEIF/AVIF 实际样本、实体手机以及升级后的真实 Zone SSO。照片墙虚拟化已在第三步接入；目录自动分层与收藏持久化仍属于后续工作。BuckyOS CLI/API、共享协议和分发 skill 未改变，系统手册无需更新；本仓库的安装清单、接口说明、README 与 AGENTS 已同步。


## GPS 位置读取（0.7.1）

照片详情按需请求 `GET /photo-album/api/photo-location/<photo_id>`，沿用 owner 鉴权。HTTP只验证来源/文件、读取SQLite缓存和排队，不同步执行元数据工具。响应包含 `state`（pending/ready/empty/error）、`latitude`、`longitude`、`error`；error为稳定的错误代码，工具不可用不能当作没有GPS。`?retry=1`仅把失败记录重新排队，无自动失败重试循环。

后台复用单元数据线程，每张正在整理的照片结束后优先处理位置请求，执行ExifTool只读查询（禁用个人配置、只选GPS坐标与datum，8秒超时、2MiB输出上限）。支持Windows独立版或配置的Perl版；应用不执行写标签参数。坐标必须为有限数字且在合法范围，明确非WGS84 datum不直接链接地图。只读当前物理文件的内嵌GPS，不继承原版位置，不编辑GPS，不从XMP旁车添加或合并位置。文件路径含换行时拒绝交给参数行接口。

schema8新增 `photo_locations(photo_id,size,mtime,state,latitude,longitude,error)`，外键随来源/照片索引删除；升级前备份v7数据库。缓存只随详情请求创建，包含没有GPS的结果；原文件size/mtime变化后失效。读前后核对文件状态，过期结果不能覆盖新任务；GPS缓存不更新时间轴revision，不触发全库元数据重扫或照片重排。缓存可删除重建，GPS正式来源仍是原照片。

界面等待期间不阻塞XMP编辑；每秒查询一次pending结果，30秒后提供手动重试。切图/关闭详情停止轮询并忽略迟到响应。有坐标时显示方向与数值，以及OpenStreetMap外链；没有地图组件、瓦片请求、地名查询或API key成本。只有用户点击外链才向地图服务提供坐标，链接禁止发送Referer。未读取到GPS时显示明确提示，不推断城市或使用其他照片的位置。

依据：[ExifTool官方安装说明](https://exiftool.org/install.html)、[GPS字段](https://exiftool.org/TagNames/GPS.html)、[OpenStreetMap链接格式](https://wiki.openstreetmap.org/wiki/Browsing)。真实JPEG与HEIC只读验证见联调记录。容器试验包仍不包含ExifTool；若运行环境未提供该工具，GPS不可用，不表示原照片没有位置。

0.8.0在上述GPS基础上增加可配置的按需城市与静态地图；未启用时保持坐标/外链，详情之外不触发在线查询。新增服务不改变schema8或GPS缓存，详见[地图接入](photo-maps.md)。
