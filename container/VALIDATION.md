# Windows 容器交付验证记录

日期：2026-11-26。平台：已安装 BuckyOS Full 0.7.0（849bec4ee5e7）、CLI 0.7.200、Windows WSLC。使用既有 paios/aios 镜像及 ext-core 工具卷，Python 3.12.16，未安装新的第三方依赖。

## 已验证

- 同一 script PIKG 包含 Luz Web、server.py、library.py、容器入口和许可证，包结构与内容验证通过。
- 不带外部照片挂载的独立试验应用安装成功，版本 0.2.0 → 0.2.1 的升级任务 Succeeded。
- 0.2.1 被平台报告为 READY / healthy；容器实际运行该版本，应用持久数据目录中预先写入的标记在升级后仍存在。
- 通过 BuckyOS app restart 重建试验容器，任务 Succeeded；重启后 READY、运行版本 0.2.1，持久数据标记保留。
- 实际 HTTP：根路径 302 到相册，页面 200，未登录照片 API 401；公网应用域名 302 到 BuckyOS 登录页。
- 独立 WSLC 容器直接只读挂载六张合成图片：两个来源共六张、真实 FFmpeg JPEG 预览、索引重开、来源移除均通过；写入被 EROFS（errno 30）拒绝，所有原图哈希保持不变。
- 4 项原有鉴权/来源接口回归与 3 项新网关边界测试通过。
- 没有读取或更改私人图库，没有升级现有 native Luz，没有修改系统二进制或系统配置来绕过校验。

## 阻塞：Windows 安装校验误判容器绝对路径

复现条件：script App 声明 /photos 外部挂载，InstallParams 选择 BuckyOS 根目录内的合成目录，access=read_only。

1. app fetch 给出 config/target/trust READY、install OFFLINE_READY。
2. app install 提交后的 verify 返回 VerificationFailed。
3. failed check 为 mount_container_path，subject=/photos，detail 为 “container mount path must be absolute and contain no traversal”。mount_target_path 与 mount_access 均通过。
4. 去掉挂载，安装成功；同一路径通过 WSLC 直接挂载可以工作。

源码原因：control_panel 的 is_safe_absolute_path 使用宿主平台 std::path::Path::is_absolute()。Windows 规则将 /photos 视为没有盘符的路径，Linux 容器目的路径不应使用这套判断。本轮同时核对了上游 main，该实现仍存在。

定位：[app_install_driver.rs](https://github.com/buckyos/buckyos/blob/main/src/frame/control_panel/src/app_install_driver.rs)，verify 的 mount_container_path 与 is_safe_absolute_path。

修复应按目标容器的 POSIX 语义校验目的路径，并让预检查与最终 verify 使用一致规则。需覆盖 Windows 下 /photos 可用、相对路径/父级穿越/Windows 盘符形式作为容器目的路径被拒绝等用例；不要简单删除路径检查。

## 能力边界：安装目录外的原位置照片

AppLoader 的 resolve_external_mount_host_path 明确要求宿主目标相对于 BUCKYOS_ROOT，拒绝盘符和 ..。即使修复上述目的路径校验，也不意味着可以直接挂载其他磁盘上的照片目录。

这属于当前挂载合同的限制，需要平台提供 owner 选择/授权外部宿主目录并生成挂载的流程，或明确另一条受支持的管理员配置方式。本轮没有用目录联接、篡改计划、原始 container_param 或放宽系统校验绕过限制。

定位：[app_loader.rs](https://github.com/buckyos/buckyos/blob/main/src/kernel/node_daemon/src/app_loader.rs)，resolve_external_mount_host_path。

## 配置差异

bash_envs 被保存在 ServiceSpecConfig，并随 app_instance_config 进入容器，但没有导出为同名进程环境变量。容器内已确认 LUZ_ZONE_HOST 不在 os.environ；Luz 改为读取下发配置后成功启动。应澄清平台合同，不能假定字段名字意味着自动注入环境变量。

## 手册与代码范围

本轮使用 buckyos_app_dev 与 buckyos_dev_release 手册，核对了 package/storage/packages 引用。新增内容仅在 Luz：容器入口、单包准备脚本、测试及报告；BuckyOS 的 CLI/API/运行时实现未改，因此未修改系统分发的 skills。挂载与 bash_envs 差异作为上游反馈证据保留，不能把手册中的目标能力当作本轮已验收结果。

## 未完成的验收

标准安装流程中的照片挂载、真实图库访问、已登录用户的公网 API/照片浏览、真实手机访问尚未通过。本次证明了“单包内容与容器托管”可行，以及“容器自身只读照片处理”可行；二者通过平台安装器连接的完整流程仍被挂载问题阻塞。

不会将安装任务 Succeeded 或直接 WSLC 测试替代完整端到端验收。原型继续保持 native 运行。


0.7.1 原照片GPS查询依赖ExifTool，当前试验镜像未携带该工具；在环境另行提供工具前不把位置读取视为已验收。Web PIKG不包含原生工具。

0.8.0复制photo_maps.py与web/maps.js，Key由部署后的设置保存到data，不随试验包发行；真实容器地图API、网络和GPS链路未验收，native Google真实调用需用户配置自己的Key。
