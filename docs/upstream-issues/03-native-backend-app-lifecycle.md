# [Discussion] 是否将普通第三方 native 后台 App 纳入 PIKG 的安装、托管与升级流程

### 希望明确的产品方向

是否计划支持普通第三方 App 通过 PIKG 声明并托管宿主机后台进程？例如 Luz 的 Web 前端 + Python 后台，用户安装一个应用包后，由 BuckyOS 负责启动、状态、日志、重启和升级。

这是一项能力建议与范围讨论，不将当前未开放的形式描述为现有支持合同中的 bug。若暂不支持，希望文档明确不同 edition、平台及包类型对应的运行方式。

### 当前实现

2026-11-27 核对上游 main `382af55e49e3480dd424f5cfaed5364d905ebcf5`：

- [app_loader.rs](<https://github.com/buckyos/buckyos/blob/382af55e49e3480dd424f5cfaed5364d905ebcf5/src/kernel/node_daemon/src/app_loader.rs#L168>) 已有 `NativeAgent` 与 `NativeScript`，并非完全没有 native 进程托管。
- [native_script_manifest](<https://github.com/buckyos/buckyos/blob/382af55e49e3480dd424f5cfaed5364d905ebcf5/src/kernel/node_daemon/src/app_loader.rs#L1768>) 要求 App 出现在该 edition 的预装 script 清单中，否则返回 `is not a preinstalled script app of this BuckyOS edition`；随后由节点自身的 Deno 启动。它不等于普通第三方 Python/可执行程序的通用后台入口。
- [ProductProfile::admit_app](<https://github.com/buckyos/buckyos/blob/382af55e49e3480dd424f5cfaed5364d905ebcf5/src/kernel/buckyos-api/src/product.rs#L417>) 的产品准入与具体运行方式是两层判断，Full 的准入范围不能直接理解为任意 native 后台均可运行。
- [native_app.rs](<https://github.com/buckyos/buckyos/blob/382af55e49e3480dd424f5cfaed5364d905ebcf5/src/kernel/node_daemon/src/native_app.rs>) 已有进程记录与生命周期基础设施，可作为评估复用的起点。

### Luz 暴露出的交付问题

当前 native 原型的 Python 后台由单独的宿主安装脚本与 Windows 用户启动项管理，BuckyOS 中的 App 包和这个后台不处于同一套发布/升级流程。这样可以本机开发，但将 PIKG 分享给其他用户并不自动完成后台安装。

另一个方向已做试验：前后端合为 script PIKG，在平台 Worker 容器中运行；无照片挂载版本已通过安装、升级、重启和持久数据验证。照片挂载链路仍有独立问题，不能称为完整相册交付已经验收。因此 native 托管应作为产品选择评估，而不是为规避容器安装 bug 而临时绕过平台。

### 如果纳入支持范围，建议的最小合同

1. **包声明**：明确运行形式、目标 OS/架构、入口、参数和所需 runtime。Python/FFmpeg 等依赖应由受支持的运行时或扩展工具机制解析；安装前检查，不隐式依赖用户 PATH。
2. **统一生命周期**：node-daemon 管理启动、停止、重启、退出状态、崩溃退避、健康检查与日志；停止/卸载时处理子进程，避免遗留独立后台。
3. **统一平台接入**：复用 AppInstance 身份、端口分配、网关路由、登录接入、运行配置及持久数据目录合同，使应用主要适配入口即可在受支持的运行时之间复用业务代码。
4. **完整升级事务**：包版本与运行后台保持一致，代码替换和数据保留规则明确；失败可诊断，支持恢复到可运行状态。卸载停止后台，按合同处理应用数据，保留用户原始照片。
5. **明确节点与信任要求**：只调度到满足 OS/架构/runtime 条件的节点；安装界面明确 native 后台使用的宿主账号及其权限，owner 确认信任后安装。

建议先确定是否支持、适用哪些 edition，以及是否限制入口类型；再用一个普通第三方 App 做最小端到端验收，避免把它伪装成 Agent 或加入系统预装清单作为通用发布办法。

### 权限边界

**进程托管不等于操作系统沙箱。** 若进程继承 Windows 当前用户身份，它可能拥有该账号可用的文件和网络权限，应用自己的只读约束只适用于可信应用行为。首版可以明确采用“完全信任的 native App”模型；独立 OS 身份或沙箱可另行设计，不能将安装后的目录授权 UI 宣称为强隔离。

HTTP 登录/ACL 保护远程访问，也不等于限制后台进程直接访问宿主文件。

### 验收建议

- 在声明受支持的 Windows 环境中，只安装一个 PIKG，即可启动 Web + native 后台；依赖未就绪时给出可操作的错误。
- 从平台启动、停止、重启与查看日志；应用异常退出后按策略恢复，节点重启后按期望状态启动。
- 升级后实际进程运行新版本，设置/索引保留；失败能够恢复并显示真实状态。
- 卸载不残留后台进程，不误删原图库；普通第三方 App 无需修改 BuckyOS 的产品预装清单。

关联 [#361](https://github.com/buckyos/buckyos/issues/361)：该议题关注 native-app-runtime 的设备原生能力。本建议聚焦第三方后台应用的 **PIKG 交付和生命周期合同**，可以复用已有 native 基础设施，但需要先明确产品支持边界。
