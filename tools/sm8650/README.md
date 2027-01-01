# 在 WSL 准备一加 12 的 ACK 6.18 工作区

在现有工作分支的根目录运行。将独立的集成目录放在 WSL 的 Linux 文件系统，构建前检查虚拟磁盘所在的 Windows 卷余量。默认验证只读，只有 `--sync` 会获取源码和创建链接。

```sh
root="$HOME/OP12-6.18/ack618"
# 将 https_proxy 预先设为 WSL 可访问的 HTTP 代理。
python3 tools/sm8650/workspace.py "$root" --sync
python3 tools/sm8650/workspace.py "$root"
cd "$root"
tools/bazel --host_jvm_args=-Xmx1050m --host_jvm_args=-XX:ActiveProcessorCount=2 query //common:kernel_aarch64
```

- 需要 Python 3、Git 和支持符号链接的文件系统。脚本不安装系统包，不写全局 Git 设置，不修改已检出的版本或清理已有改动。下载中断后重跑同一命令，可复用已完成的仓库。单个未完成的 pack 可能需要重传。
- [锁定清单](sources.lock) 中的 AOSP 项目取自 [官方 superproject](https://android.googlesource.com/kernel/superproject/+/5407dcf1f247e8096bcc2438fffbac636915e97d/)，路径和仓库名来自 [原 manifest](https://android.googlesource.com/kernel/manifest/+/144e13a87fc59365452c1630c9bdec7dbbeef50c/default.xml)。只同步所用项目。大仓库按末尾列出的目录使用 Git cone 模式稀疏检出，包含这些目录上层的文件。
- CodeLinaro 的 SoC、Bazel 规则和设备树采用 [同平台参考的固定点](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/README.md)。保持上游源码原样。这里只挂接官方 Kleaf 入口及 common 时间戳目录。没有引入参考项目的设备裁剪、全局编译开关或设备镜像。
- 构建工具随源码提供。Kleaf 默认禁用额外网络下载。核对 `common/bazel/constants.scl`，应选择 r596125 与 Rust 1.91.1.p5。使用 `//common:kernel_aarch64`，单独的 16K 目标不在本次范围内。
- [首阶段模块对照](../../docs/sm8650/early.md) 使用原厂 6.1 的一加模块仓库和可选 MSM 参考树。它们用于审查设备差异，保留在集成目录外。

使用 `--manifest` 将校验通过的项目及精确版本输出为 Kleaf 的 SCM 元数据。例如在工作分支根目录运行以下命令，构建时传入 `--repo_manifest="$root:$root/out/sm8650.xml"`。XML 不描述稀疏目录，复现下载时仍以 sources.lock 为准。

```sh
mkdir -p "$root/out"
python3 tools/sm8650/workspace.py "$root" --manifest > "$root/out/sm8650.xml"
```

14 个外置模块的合并构建、源码补丁和跨模块 CRC 校验见 [Gunyah 和固件模块](../../docs/sm8650/gunyah.md)。

[平台合并目标](../../docs/sm8650/platform.md)包含上述 14 个模块以及 SMEM、硬件锁、socinfo、IPCC 和 3 个引脚相关模块。使用 `pineapple_platform` 可在一次构建中覆盖全部 21 个模块。验证时给 `verify_gunyah.py` 加 `--platform`，用 `check_pineapple.py` 另行核对一加 6.1 的源码表。

[一加 12 早期模块](../../docs/sm8650/early-phy-sched.md)的 `pineapple_early` 目标合并 24 个模块，包括两个 UFS PHY 和 sched-penalty。使用 `verify_gunyah.py --early`、`check_pineapple.py --ufs` 和 `check_callbacks.py` 核对依赖、原厂标定与选定的 kCFI 调用。WALT 主模块和 UFS 主控制器尚未接入。

[WALT 与一加 Frame Boost 预检](../../docs/sm8650/walt-probe.md)使用已有的 4 KiB 构建缓存和固定的本地参考源码。脚本只生成临时位码，检查布局和静态依赖。两个 probe 补丁不参与 DDK 构建。

[四组调度联合预检](../../docs/sm8650/sched-probe.md)用 `sched_probe.py` 交叉检查实际位码导出和现有 symvers。加 `--require-kmi` 时，缺少内核导出会以非零状态结束。另用 `check_sched_cases.py` 运行主机边界测试。

[一加 UFS 扩展预检](../../docs/sm8650/ufs-probe.md)使用 `ufs_probe.py` 在隔离副本编译四个扩展和临时 ACK 核心，用 `--require-kmi` 检查真实符号缺口。运行 `check_ufs_cases.py` 另行验证查询和休眠的主机模拟用例。

给 UFS 预检添加 `--esi` 会同时启用 `--hooks`，对照实际 vmlinux 并编译独立 ESI 路径和 IPC 日志。用 `minidump_probe.py --cases` 继续检查 IPC 的两个厂商依赖和 DMA 迭代。详见[复现步骤和缺口](../../docs/sm8650/ufs-probe.md#esi-中断及日志链路)。

[完整 UFS 主控和硬件加密预检](../../docs/sm8650/ufs-probe.md#完整主控和硬件加密)用 `ufs_host_probe.py --cases` 编译并链接六个主控对象的 LLVM 位码，检查 QTI、HWKM、TME、诊断依赖与 12 处 kCFI 调用。加 `--require-kmi` 检查全部缺口。主控本身尚未进入 DDK。

[存储依赖和板级模块](../../docs/sm8650/storage.md)使用已有 GKI 及 `pineapple_early` 配置，先运行 `storage_ddk.py`，再分析 `pineapple_storage` 联合目标。已构建的 40 个模块用 `verify_gunyah.py --storage` 与 `check_callbacks.py --storage` 复核。时钟和完整互连的候选检查包含在 `ufs_host_probe.py --cases` 中。

[一加 12 SMMU 和 fastmap](../../docs/sm8650/iommu.md)以已有的存储配置为输入。用 `iommu_probe.py --cases` 做设备树、位码和主机测试，`iommu_ddk.py` 准备四个新目标。合并目标 `pineapple_iommu` 包含 44 个模块。用 `verify_gunyah.py --iommu` 和 `check_callbacks.py --iommu` 检查实际产物。

[诊断、RPMh、互连和时钟](../../docs/sm8650/fabric.md)用 `fabric_ddk.py` 准备 18 个目标。合并目标 `pineapple_fabric` 包含 62 个模块。使用 `verify_gunyah.py --fabric` 和 `check_callbacks.py --fabric` 复查实际产物。`ufs_link_probe.py --require-kmi` 只接受已构建的提供方，当前预期缺三个符号。`kmi_review.py` 在临时目录验证清单配对，不修改正式 ABI。

[隔离核心 ABI](../../docs/sm8650/core-abi.md)以固定的 GKI 缓存和 62 个 DDK 产物为输入。运行一次 `core_abi.py --modules` 即可重放 20 个对象、生成首次链接 ELF、对比两份 STG 并检查六个候选模块。原 10113 项必须完全相同，扩展结果必须逐项匹配 [10 个新增接口](core-abi.expected)。扩展比较仍返回差异，正式 ABI 待审。

[国行 PJD110 固件核对](../../docs/sm8650/pjd110.md)使用 `pjd110_inventory.py`，需要已解包的 CN01 目录、匹配的候选报告和本地 lz4。检查九个输入哈希、四份加载清单、原厂导入和导出、软硬依赖、F2FS 加密要求、24 个 DT 合并结果和 6.18 同名模块。只读固件，产出统计与对照清单，无需运行刷机软件。

[一加 12 中断、CPUCP 与供电](../../docs/sm8650/power.md)用 `power_ddk.py` 准备 20 个新增模块，`check_power_cases.py` 在主机模拟实际厂商 SCMI 命令。公共目标 `pineapple_power` 包含 80 个模块，`waffle_power` 包含 82 个。用 `verify_gunyah.py --power` 和 `check_callbacks.py --power` 检查产物。`core_abi.py --power` 可生成扩展到 88 项的隔离报告。国行清单现在按报告选择对应的 DDK 集合。两批内核基底有别，仍需正式 ABI 评审与实机验证。

[一加 12 调度和调频](../../docs/sm8650/waffle-scheduler.md)用 `core_abi.py --waffle-sched` 在独立副本中准备 18 个候选并与 82 个 DDK 核对。运行 `check_waffle_sched_cases.py` 可单独模拟初始化、任务选择、组 boost、限频和四域频率映射。国行早期清单使用 100 项报告，旧的 68 和 88 项入口仍可运行。

[一加 12 调度软依赖](../../docs/sm8650/waffle-performance.md)用 `core_abi.py --waffle-perf` 加入 msm_performance，形成 101 项联合报告。`check_performance_cases.py` 独立检查 WALT 数据汇总和 PLH 表的 SCMI 发送。硬依赖覆盖率仍按国行 144 项计算。

[一加 12 CPU 温控](../../docs/sm8650/waffle-cooling.md)用 `core_abi.py --waffle-cooling` 加入 thermal_pause、cpu_hotplug，含前批性能软依赖共 103 项。用 `check_cooling_cases.py` 单独模拟暂停并集、外部离线与退出。国行检查新增 pjd110-cooling.tsv。该批早期清单见提交 f63552c11。

[温度传感器与限流](../../docs/sm8650/waffle-sensors.md)用 `core_abi.py --waffle-sensors` 加入 qcom_tsens、bcl_pmic5 和 thermal_minidump。已有 106 项报告时可以单独运行 `check_sensor_cases.py "$root" "$msm61"`、国行检查和 [pjd110_pending.py](../../docs/sm8650/pjd110-source-review.md)。当前 pjd110-early.tsv 对应 106 项报告。另输出 47 个待办模块的代表性 C 文件及 18 个后续加载模块的来源核查表。

[国行实机与单 boot 兼容性](../../docs/sm8650/pjd110-boot.md)使用已有权限采集 `pjd110_live.sh` 的私有输出。为 `pjd110_inventory.py` 同时提供 `--baseline` 和 `--target-symvers` 可复查加载分支、实机选树、Build ID、厂商跨阶段依赖、系统 GKI 候选及联合 depmod。默认不访问设备。原始记录保留在仓库外。
