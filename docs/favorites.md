# 收藏与体验验收

当前 0.5.0 已将收藏改为用户目录旁车，并增加 revision 冲突保护和旧收藏迁移。当前格式、API、身份边界和恢复步骤以 [可携带收藏 v1](portable-favorites.md) 为准。以下为 0.3.x 初版实现和历史验收。

## 数据与边界

0.3.0 使用 SQLite schema 4，收藏记录保存在 Luz 数据目录的 `library.sqlite`：`favorites(photo_id, created_at)`，通过外键关联照片 ID。只写 Luz 数据，不改原图、EXIF、文件名或文件夹；没有 sidecar。收藏按照片日期排序，不按收藏时间排序。

当前仅相册 owner 可访问，使用同一 owner 的手机和电脑共享收藏。离线来源保留收藏；扫描确认文件删除或用户移除来源时级联清理。移动、重命名照片会产生新索引身份，不自动继承收藏。从 schema 3 升级先生成 `library-v3-backup.sqlite`；旧 v1/v2 直接升级时保留对应版本备份。回滚必须恢复匹配的代码和数据库。

## HTTP

- `GET /photo-album/api/favorites/<photo_id>`：查询收藏状态。
- `POST /photo-album/api/favorites/<photo_id>`，JSON 严格为 `{"favorite": true}` 或 `{"favorite": false}`：幂等设置收藏状态。
- 响应包含 `id`、`favorite`、`source_id`、`source_favorite_total`、`favorite_total` 和 `favorites_revision`。
- `photos` / `timeline` 接口增加 `favorites=1`，可与 source、相册、搜索和年月筛选组合；照片 DTO 增加布尔 `favorite`。
- status 和来源摘要增加收藏数量。收藏 revision 独立递增，只有收藏列表的分页版本包含它；普通照片列表不会因收藏操作失效。来源/照片索引变化仍会使对应分页失效。
- 复用 owner 鉴权、请求大小限制、同源检查和 JSON 校验。未登录、其他用户、restricted 身份不能读写收藏，原图写接口仍为 405。

查询从收藏 ID 集合筛选照片，避免空收藏/少量收藏遍历全库。HTTP 查询不探测原图，索引日期与尺寸仍由后台单工作线程渐进补齐。

## 交互

侧栏与手机底栏提供独立收藏入口，保留来源筛选。大图星标按钮与 F 键可切换，保存成功后更新卡片星标和计数。写入中禁用重复操作；失败保留原状态并允许重试。读取状态失败时先重试确认状态，避免错误覆盖。

取消收藏时大图继续显示当前照片，关闭后更新列表并恢复附近位置。关闭大图期间才完成的保存也会刷新收藏页；快速切图、关闭或再次打开同一照片不会被旧请求覆盖。跨设备更新在返回页面时或周期状态检查后提示刷新；当前可见会话最多约 15 秒发现变化，不是实时推送。

方向键移动照片/相册焦点，Enter/空格打开，Esc 关闭，F 收藏，/ 搜索，? 查看帮助。输入框及组合键不触发单键快捷操作。时间轴采用一个 Tab 入口，跨页方向键按需加载；关闭大图恢复焦点和位置。手机四栏导航，隐藏侧栏不参与焦点；大图操作按钮最少 44px，纵向或多指手势不会被当作横滑切图。

## 可复现验证

```powershell
python -m unittest -v test_server test_gateway test_sources test_container test_metadata test_timeline test_albums test_favorites
node --test test_session.mjs test_source_ui.mjs test_timeline.mjs test_albums.mjs test_favorites.mjs
python -X utf8 tools/timeline_fixture.py --count 100000
python -X utf8 tools/query_benchmark.py --database .local/timeline-100000/library.sqlite
```

夹具仅绑定 127.0.0.1，使用合成索引与示例图片；收藏写入仅作用于夹具自身数据库。页面左下角可展开渲染指标。`query_benchmark.py` 通过只读 SQLite 连接调用实际查询函数，不启动扫描或元数据线程，不访问原图，也不写入数据库；可用 `--database` 指向已安装索引。时间是本机查询耗时，不能代表公网下载或首次原图解码。

2026-11-27 验证：完整后台 70 项通过；查询优化后相关 35 项再通过；前端 51 项通过，无跳过。浏览器检查覆盖收藏新增/取消/刷新持久化、来源切换、失败恢复单测、键盘导航、搜索输入边界、关闭大图恢复、320/390px 手机布局和十万记录虚拟窗口。

十万合成照片、约一万收藏：五轮查询中位数，收藏首屏 25.38ms、收藏末页 79.98ms、收藏年月 21.84ms。最终收藏页面首批卡片 457ms，测得渲染峰值 11.3ms，无超过 50ms 的长任务。所测导航序列最多同时挂载 120 张、缓存 240 张；实现上限仍为 360 / 720。收藏取消后和手机重排后检查卡片不越出页面块。合成数据反复使用示例图片，不代表十万张原图解码性能。

已部署真实索引 149,772 张，后台仍在补齐元数据；五轮只读查询中位数：照片首屏 51.79ms、末页 306.72ms、年月 303.22ms、空收藏 2.82ms。末页单次峰值 1180.31ms，存在后台读写及冷缓存波动。原始结果保存在忽略的 `.local/favorites-*-benchmark*.json`。物理手机触摸、弱网与真实库全量元数据完成后的稳定态性能尚未实测。

0.3.2 的 schema 5 将已识别的原版/编辑版收藏同步到两侧 ID，展示与统计只取可见版本；任一文件移除后保留另一侧收藏。见 [编辑版](edited-photos.md)。
