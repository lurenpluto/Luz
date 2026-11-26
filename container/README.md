# Luz 容器交付验证

本目录复用 Luz 的前后端，构建一个包含 Python 服务和 Web 文件的 script PIKG，由 BuckyOS 的 paios/aios Worker 容器运行。原 native 安装方式保留。这里是独立试验应用，不覆盖已有 Luz，也不是已完成照片挂载的发行版本。

## 环境

BuckyOS Full、可用的容器运行时、paios/aios 和已就绪的 ext-core 工具卷。Python 与 FFmpeg 来自现有平台工具，不新增 pip/npm 依赖。Windows 已用 WSLC 验证；Docker/Linux 未在本轮实测。

## 构建

在 Luz 根目录运行：

```powershell
python container/prepare.py --name luz-container-dv --owner your-owner --version 0.2.1
buckyos pikg build ./.local/container-project/dapp_meta
buckyos pikg pack ./.local/container-project/dapp_dist
```

输出是 `.local/container-project/dapp_dist/luz-container-dv-0.2.1.pikg`。可重新生成的 payload 和元数据均在忽略目录中。payload 只拷贝明确列出的代码、Web 和许可证，不包含照片、索引、配置或凭据。改变名称、发布者或版本后重新构建，旧包需另存用于回滚。

同一 script 子包携带前后端，入口是 `main.py`。容器监听平台给定的 `BUCKYOS_SERVICE_PORT`；使用 `BUCKYOS_DATA_DIR` 保存 SQLite 和缓存。FFmpeg 要求实际路径语义，因此当前沿用文件目录存储。正式发行时还应明确索引与缓存的保留策略。

## 安装参数

安装参数 JSON 示例（路径与账号按目标机器替换）：

```json
{
  "source": "H:/work/Luz/.local/container-project/dapp_dist/luz-container-dv-0.2.1.pikg",
  "owner_user_id": "your-owner",
  "policy": "local-developer",
  "plan": ".local/container-project/install-plan.json",
  "install_params": {
    "bash_envs": {"LUZ_ZONE_HOST": "your-zone.example.com"},
    "external_mount_points": {
      "/photos": {"target_path": "local/luz-container-dv/photos", "access": "read_only"}
    }
  }
}
```

```powershell
buckyos --non-interactive --yes --input ./.local/container-project/fetch-input.json app fetch
buckyos --non-interactive --yes app install ./.local/container-project/dapp_dist/luz-container-dv-0.2.1.pikg --plan ./.local/container-project/install-plan.json --policy local-developer --no-wait
```

**本轮 Windows 上此挂载计划通过预检查，但在提交后的 verify 阶段失败。** 详情见 VALIDATION.md。去掉 `external_mount_points` 后可以验证安装、页面、鉴权拒绝、升级和重启，但不能从设置添加照片，因为 `/photos` 尚未挂载。不能把这种安装称为完整的照片访问验收。

当前入口从 `app_instance_config.node_execution_spec.service_spec_config.bash_envs` 读取 Zone 域名：已实测自定义 bash_envs 没有导出成进程环境变量。App 域名来自实际下发的 app_host_name，而不是展示名。身份验证仍只允许安装 owner，由宿主 Control Panel 核验；仅在明确选择平台网关时允许 host.wslc.internal / host.docker.internal。

容器内的目录选择和来源添加只接受 `/photos` 及其子目录。它们是已挂载的容器路径，不是 Windows 磁盘选择器。添加新的宿主机磁盘位置需要安装配置和挂载能力配合，Luz 不能自行看到未挂载的目录。

## 验证入口

`test_container.py` 验证显式网关选择和身份服务器边界。原有 test_server、test_sources 继续覆盖用户鉴权和来源管理。

`probe.py` 只用于六张合成 BMP：`family/sample-1.bmp` 至 `sample-3.bmp`、`travel/sample-1.bmp` 至 `sample-3.bmp`。它在独立容器中对只读 `/photos` 验证索引、两来源、FFmpeg 预览、重开数据库、移除来源和拒绝写入；不要对私人图库运行。

测试容器把打包的 payload 只读挂到 `/app`，probe.py 单独挂到 `/probe.py`，设置 `PYTHONPATH=/app`，把合成目录只读挂到 `/photos`，并挂载现有 `buckyos-tools:/opt/buckyos/tools:ro`；入口为 `/opt/buckyos/tools/bin/python3 /probe.py`。独立运行测试不等于平台安装器已能创建挂载。

验证日志、安装计划、任务与状态证据保存在 `.local/container-project/`。系统源码未在本轮修改，真实照片未接入。
