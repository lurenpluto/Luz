# [Bug] Windows 安装校验使用宿主路径规则，误拒绝 Linux 容器挂载目标 /photos

### 问题

在 Windows / WSLC 上安装带外部只读挂载的 script App 时，合法的 Linux 容器目标路径 `/photos` 被安装器判定为非绝对路径，安装在 `verify` 阶段失败。宿主目录位于 `BUCKYOS_ROOT` 内，宿主路径及访问模式检查均通过。

### 环境与核对范围

- 实测：BuckyOS Full 0.7.0，构建 `849bec4ee5e7`，Windows x86_64 / WSLC，CLI 0.7.200。
- 工作镜像：`paios/aios:0.7.0-849bec4ee5e7-amd64`。
- 2026-11-27 核对上游 main `382af55e49e3480dd424f5cfaed5364d905ebcf5`，相同校验实现仍存在；未在该最新提交重新构建运行。
- 场景来自 Luz 容器交付试验；使用合成图片，没有接入私人图库。

### 复现步骤

1. 在已激活的 Windows Full 节点中准备一个可安装的 script PIKG，在 AppDoc 的 `service_config_tips` 下声明：

```json
{
  "external_mount_points": {
    "/photos": {
      "mount_point_name": "照片目录",
      "access": "read_only",
      "reason": {"zh-CN": "只读展示原位置照片"}
    }
  }
}
```

2. 在实际 `BUCKYOS_ROOT` 下创建 `local/luz-mount-repro/photos`，放入少量测试图片。此步骤不涉及安装目录之外的磁盘访问。
3. 使用如下 `fetch-input.json` 生成安装计划，替换包路径和 owner：

```json
{
  "source": "./mount-repro.pikg",
  "owner_user_id": "your-owner",
  "policy": "local-developer",
  "plan": "./install-plan.json",
  "install_params": {
    "external_mount_points": {
      "/photos": {
        "target_path": "local/luz-mount-repro/photos",
        "access": "read_only"
      }
    }
  }
}
```

```powershell
buckyos --non-interactive --yes --input ./fetch-input.json app fetch
buckyos --non-interactive --yes app install ./mount-repro.pikg --plan ./install-plan.json --policy local-developer --no-wait
```

4. 查看安装任务的 verification。实测 `app fetch` 给出 config/target/trust `READY`、install `OFFLINE_READY`，提交安装后却失败。

### 实际结果

```text
[verify/VerificationFailed] verification report has failed checks
check:   mount_container_path
subject: /photos
passed:  false
detail:  container mount path must be absolute and contain no traversal
```

`mount_target_path` 和 `mount_access` 均通过。上述示例的宿主相对目录名经过泛化，错误类型及容器路径来自实测。

对照验证：同一 PIKG 去掉 `external_mount_points` 后可安装；独立 WSLC 容器直接挂载 `/photos:ro` 可以索引合成图片，写入返回 `EROFS`。后者只证明容器能处理该路径，不代表平台安装链路通过。

### 原因定位

[app_install_driver.rs](<https://github.com/buckyos/buckyos/blob/382af55e49e3480dd424f5cfaed5364d905ebcf5/src/frame/control_panel/src/app_install_driver.rs#L1483>) 的 `is_safe_absolute_path` 对容器目标调用宿主平台的 `std::path::Path::is_absolute()`。Windows 下 `/photos` 缺少盘符，因此被判定为非绝对路径；但目标运行时是 Linux 容器，应使用其路径语义。

`verify` 对 data/local_cache/external 三类挂载共用这段判断。实机确认的是 external 挂载，其余两类的影响需补充回归。

### 预期与验收建议

- 根据目标运行时校验容器路径，避免随安装器宿主 OS 改变；宿主来源路径继续独立校验。
- Windows 与 Linux 测试均接受 `/photos` 及合法嵌套/中文容器路径；拒绝相对路径、父级穿越以及不符合 Linux 容器路径合同的 Windows 盘符/UNC 写法。
- 保留边界检查，不能通过删除验证来修复；预检查与最终 verify 应采用一致规则。
- Windows / WSLC 真实安装带 `/photos` 的只读挂载，验证应用可读、写入失败，重启后仍可用。

本问题与 [#763](https://github.com/buckyos/buckyos/issues/763) 的 Windows 宿主路径 `\\?\` 前缀问题不同：这里在安装校验阶段误拒绝容器目的路径，尚未执行 WSLC 创建。安装目录之外的宿主目录授权属于另一项能力需求，不包含在本 bug 修复范围内。
