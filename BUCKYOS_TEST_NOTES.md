# Luz 的 BuckyOS 联调记录

此文档记录可复用的系统接入结论。个人部署地址、照片清单、安装任务标识和本机备份保留在忽略的 `.local/` 中。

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
