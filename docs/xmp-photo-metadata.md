# XMP 照片信息（0.6.0 格式 / 0.7.0 界面）

照片信息正式保存在图片旁的 XMP 文件，Luz 没有私有数据库副本。打开大图，点击“详细信息”或按 I，在侧栏直接编辑标题、说明和标签，点击“保存修改”写入。每行一个标签，逗号不是分隔符；重复标签按原次序去重。保存后关闭、重新打开会从磁盘读取，其他软件的修改可直接看见。Esc 优先收起信息侧栏，回到原来的大图。切图或收起侧栏会在当前页面内存暂存未保存草稿，网页刷新后不保留。侧栏保持展开时，跟随当前照片按需读取；过期响应不会写入另一张照片。

## 字段与归属

| 页面字段 | XMP 字段 | 写入规则 |
| --- | --- | --- |
| 标题 | `dc:title / rdf:Alt / rdf:li[@xml:lang="x-default"]` | 默认语言，最多 300 字 |
| 说明 | `dc:description / rdf:Alt / rdf:li[@xml:lang="x-default"]` | 默认语言，最多 10000 字，可换行 |
| 标签 | `dc:subject / rdf:Bag / rdf:li` | 平面字符串列表，最多 100 项，每项 100 字 |

`dc` URI 为 `http://purl.org/dc/elements/1.1/`；按命名空间而非前缀识别。`fr-FR`、`zh-CN` 等既有语言内容保留。没有 x-default 时默认语言显示为空，并提示存在的其他语言；写入只增加默认语言，不把某种语言误标为默认内容。清空字段不删除整个 XMP，不清除其他语言。

只写用户实际改变的字段。评分、版权、人物、GPS、RAW 调整参数、其他应用的层级标签和自定义字段保持原值；本阶段不编辑评分、不把收藏转换成评分，也不同步 `lr:hierarchicalSubject` 等层级标签。不同软件的读取优先级可能使用这些字段，需要在目标软件选择标准 dc 字段或调整工作流。

XMP 附属于当前物理文件版本。打开 IMG_E0001.HEIC 时只编辑该文件的 XMP，不覆盖 IMG_0001.HEIC 的旁车，也不把原版说明自动继承给编辑版。保存同时按需建立或复用 `.album/items/<asset_id>.json`，原版/编辑版共享的身份与收藏不变。身份文件可能先保存成功而 XMP 写失败，届时返回失败且可以重试，不把身份记录等同于照片信息已保存。

## 文件名与移动

默认新建 `照片完整文件名.xmp`，例如 `IMG_E0001.HEIC.xmp`。已有唯一的同 stem 旁车（例如 `IMG_E0001.xmp`）且目录中只有这一张同 stem 图片时，直接复用，不新建第二份。文件扩展名大小写不影响识别；实际文件名保留。

同时存在完整名和短名旁车、大小写导致多个候选，或短名旁车对应 JPEG/RAW 等多个同 stem 图片时，返回 409 并拒绝自动选择。请由用户或原照片软件整理为唯一有效的旁车。本阶段不自动合并或删除冲突文件。

目录整体迁移、复制时带上 XMP 和 `.album`；空 Luz 索引重新导入后可读取相同信息。只改图片文件名不会自动移动 XMP，需在原软件中联动改名，或同时调整旁车名。图片内嵌 XMP/EXIF/IPTC 的标题、说明不会自动导入；本阶段只读写旁车，绝不修改原图。不存在旁车时显示空信息，并给出即将创建的文件名。

## 安全保存与未知内容

只对照片所在目录中的明确旁车文件写入；拒绝路径链接、非普通文件、不可用来源。使用 `.album/.write.lock` 复用相册协调锁，同目录临时文件、flush/fsync 和原子替换。revision 包含所选旁车名、内容及照片大小/mtime，保存前和替换前分别检查。外部修改返回 409，页面保留草稿并停止保存，用户主动“重新读取并放弃草稿”后方可继续。原子替换与检查不能阻止完全不遵守协调锁的外部软件在最终检查与替换之间竞争；避免多应用同时写同一张照片。

XML 使用 Python 标准库，无新增运行依赖。保留其他命名空间、未知元素/属性、其他描述对象、注释、处理指令、CDATA 和限定属性；属性中的换行、制表符、回车以字符引用保留。输出会规范为 UTF-8，空白排版、XML 声明和引号形式可能改变，承诺的是 XML 数据语义保留，并非字节完全相同。

只接受 XML 1.0 的 RDF/XMP 文档，对本照片使用 `rdf:about=""`。上限 2 MiB、深度 64、50000 个元素；拒绝 DTD/外部实体、损坏文件、重复受管字段、歧义语言和不能安全修改的受管字段结构。未知复杂字段完整保留；若被编辑的字段本身是不能识别的复合结构，明确拒绝覆盖。删除带其他软件限定属性的标签也拒绝，避免连带丢失数据。写权限不足时失败，不回退到 SQLite 假报成功。

## API 与性能

- `GET /photo-album/api/photo-metadata/<photo_id>` 返回 `photo_id, title, description, tags, revision, sidecar, exists, languages`。
- `POST` 同一路径，JSON 为 `{"revision":"读取所得值","changes":{"title":"新标题","tags":["旅行"]}}`；允许只提交变更字段。请求上限 128 KiB。
- 沿用 owner 鉴权、来源校验、同源请求限制；没有写图片字节的接口。401 未登录、400 请求格式、409 冲突或歧义、422 不支持/不可写、503 目录不可用或文件已保存但回读失败。

XMP 本身不新增数据库存储（0.7.1 的 schema8 另增加 GPS 缓存），不为全库创建旁车、计算哈希或读 XMP。只有进入“照片信息”时查找当前目录的候选旁车；显式保存时才按需计算照片身份指纹。普通照片查询、年月导航和预览不读取 XMP。当前搜索仍按文件名/目录，不包含照片标题、说明和标签；后续如需要搜索，再建立可重建的独立索引。

## 互通与验证

实际运行 ExifTool **13.55**，使用作者 EXIFTOOL 的 CPAN 发布包，SHA-256：`5f4c81d34ad406538c2871ad72dbfceb5d9b412b2f16cbbeb4d712d270846667`。只在临时目录解包，使用已有 Perl；不作为 Luz 依赖安装或分发。

自动双向实测：ExifTool 创建中文标题、说明、含逗号标签、法文标题、评分和 Camera Raw 曝光参数 → Luz 读取并修改默认标题、说明、标签 → ExifTool 读回核对全部值 → ExifTool 再修改 → Luz 拒绝旧 revision、重读得到新内容。包含 emoji、多行说明、语言保留及原图片字节/mtime 不变。浏览器另实测 ExifTool 在表单打开期间修改旁车，Luz 返回冲突、保留草稿、重读后可保存。

ExifTool 是本轮真实验证的独立元数据软件；digiKam/Lightroom 图形界面导入、目录监控刷新和写回策略未实际验证，不将字段兼容视为它们所有工作流通过。digiKam 官方文档支持完整文件名旁车，也提供商业软件兼容短名模式；需启用读取旁车，并只向旁车写入。Luz 对已有唯一短名旁车的支持用于这类工作流，不承诺自动处理多种图片共用短名旁车。

复现（仓库根目录，ExifTool 可指向可执行文件或配合已有 Perl 的脚本）：

```powershell
$env:PHOTO_TEST_EXIFTOOL = 'C:\Tools\ExifTool\exiftool.exe'
python -m unittest -v test_xmp
node --test test_photo_editor.mjs
python tools/album_metadata_fixture.py --port 47839
```

未提供 ExifTool 时仅跳过真实外部工具测试，其余测试仍执行。UI 使用 `.local/album-metadata-demo` 示例照片，不在用户真实目录写测试说明。

参考：[ExifTool XMP 字段](https://exiftool.org/TagNames/XMP.html)、[ExifTool 作者发布包](https://metacpan.org/release/EXIFTOOL/Image-ExifTool-13.55)、[digiKam Metadata Settings](https://docs.digikam.org/en/setup_application/metadata_settings.html)。
