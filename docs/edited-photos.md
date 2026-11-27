# 编辑版与原图查看

## 展示规则

Luz 0.3.2 只在同一照片来源、同一目录中匹配完整文件名主干 `IMG_` + 四位数字和 `IMG_E` + 同四位数字，不区分大小写，允许原版 HEIC、编辑版 JPEG 等不同后缀。每侧必须恰好一个候选；重复导出、多格式候选等歧义组全部保留。不同来源或不同目录绝不合并。这里是 Apple 导出命名规则识别，不是图像内容去重。

`.AAE` 是编辑记录，扫描只记录它的存在，不执行调整数据，也不把它当图片。存在实际编辑图片时优先显示编辑版；只有 AAE 时显示原图，并在大图详情中提示尚无编辑图片。改名后无法按上述规则配对的图片不会自动隐藏。

所有原文件及索引 ID 保留。编辑版消失且完整扫描确认后，原版重新出现；扫描错误或磁盘离线时保留未确认的记录。原版的文件名可搜索到编辑版，旧的原版时间轴定位请求转向编辑版。

## 数据与收藏

SQLite schema 5 新增 `photo_edits(original_id,edited_id)`、`photo_sidecars(source_id,folder,stem,generation)` 和 `visible_photos` 视图。时间轴、相册、收藏数量、来源数量及元数据队列使用可见照片；原文件访问保留原 `photos` 表。扫描进度按物理图片文件计数，完成后的图库数量按可见照片计数。

首次迁移根据已有索引建立关系，不需等待重扫全部磁盘；AAE 记录随后台扫描补齐。每个目录完成时重算它的关联，扫描结束时清理已确认消失的文件并重算来源。schema 4 升级前用 SQLite backup 保存 `library-v4-backup.sqlite`，原 ID 不变。回滚必须停服并一起恢复代码和迁移前数据库。

关联建立时已有收藏传播到两侧，之后收藏和取消同时更新两条内部记录；可见收藏仍计一张。这样任一版本消失时，另一版本仍保留收藏；不写照片、EXIF 或 AAE。

## HTTP 与交互

- `GET /photo-album/view-original/<id>`：已认证用户在应用内查看原尺寸。JPEG/PNG/WebP/GIF 直接读取原文件，其余格式按完整尺寸转换 JPEG，`Content-Disposition: inline`。HEIC 全图拼接、旋转由 FFmpeg 处理，复用既有缓存额度和并发限制。
- `GET /photo-album/original/<id>?download=1`：显式下载原始字节，返回 UTF-8 文件名的 `Content-Disposition: attachment`，支持 Range/HEAD。未带下载参数的既有原文件接口保持原字节读取。
- 列表新增 `original_id`、`original_name`、`has_aae`；编辑版详情显示“编辑版”。
- 查看原图不打开窗口、不导航；“适应窗口”返回 1920px 预览。原尺寸时方向键/滚动/触摸平移，禁用滑动切换照片；适应窗口时左右键和横向滑动继续切换。切换照片重置为适应窗口。F 收藏、Esc 关闭、大图返回位置沿用既有行为。

## 验证

`python -m unittest -v test_edits test_server test_heif test_favorites test_albums test_timeline`，FFmpeg、真实只读 HEIC 用 `PHOTO_TEST_FFMPEG` / `PHOTO_TEST_HEIC` 指定。覆盖迁移备份、跨来源/目录边界、歧义恢复、不同后缀、只有 AAE、收藏继承与取消、编辑图移除、原图哈希/时间不变、HTTP 鉴权、下载 Range 与真实 HEIC 全尺寸。

`node --test test_source_ui.mjs test_favorites.mjs test_timeline.mjs test_albums.mjs`。浏览器使用 `python tools/timeline_fixture.py --count 100000` 的合成数据，不暴露个人照片。
