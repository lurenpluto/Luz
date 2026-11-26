# BuckyOS 上游反馈记录

整理日期：2026-11-27。目标仓库：buckyos/buckyos。

状态：用户已确认手动创建这三个 issue，具体编号和链接待补充。下列文件保留提交时使用的正文，作为后续跟踪依据。

此前通过 GitHub 插件创建时返回 HTTP 403 `Resource not accessible by integration`，因此改为保存文件并由用户提交。

## 正文备份

以下内容已由用户提交，无需重复创建。

- [[Bug] Windows 安装校验使用宿主路径规则，误拒绝 Linux 容器挂载目标 /photos](./01-windows-container-mount-path.md)
- [[Feature request] 支持 owner 授权接入 BUCKYOS_ROOT 外的宿主目录：原位只读、多来源、可撤销](./02-external-host-directory-grants.md)
- [[Discussion] 是否将普通第三方 native 后台 App 纳入 PIKG 的安装、托管与升级流程](./03-native-backend-app-lifecycle.md)

后续可补充线上链接并关联三个 issue。其中 Windows 路径校验 bug 与外部宿主目录授权是两个独立问题；native 建议用于明确产品支持范围。

## 核对与验证

- 实机证据来自 [Windows 容器交付验证记录](../../container/VALIDATION.md)，实测版本为 BuckyOS Full 0.7.0 / 849bec4ee5e7。
- 源码核对至上游 main 382af55e49e3480dd424f5cfaed5364d905ebcf5；正文使用固定提交链接，未声称在该最新提交重新构建实测。
- 已搜索相关 issue，并区分 #763（宿主路径前缀）、#697（Zone 目录导出/后台写入）和 #361（native 设备能力）的范围。
- 三份 UTF-8 文件与拟提交正文逐字一致，Markdown 代码围栏配对检查通过；私人图库路径、Zone 账号与任务标识未包含在正文中。
- 本次仅新增 issue 草稿与此索引，没有执行运行时测试；已验证和未完成的场景分别写在正文中。
