# 一加 12 诊断、RPMh、互连和时钟

PJD110 / ColorOS 16.0.10.501(CN01)，4 KiB ACK 6.18.70。**M1 构建与 ABI 仍在进行。** 本批得到 18 个新的 ARM64 模块。此批次止于 62 个 DDK 模块。后续 [隔离核心与六个候选](core-abi.md) 已生成 UFS 主控、完整 WALT、一加调度和 Gunyah 平台模块，仍未验证设备启动。

## 实际模块

[DDK 入口](../../tools/sm8650/fabric_ddk.py)在[原 44 个模块](iommu.md)上增加以下组。时钟和互连各有自己的 trace.h，按目标隔离头文件。GCC、TCSR 和 RPMh 时钟使用固定的一加 MSM 6.1 版本。Pineapple 互连沿用[原厂编号与连接](storage.md)。SM8650 共享代码与 waffle 板级选择分开。

| 分组 | 新增目标 | 依赖核对 |
|---|---|---|
| 诊断 | debug_symbol、minidump、qcom_ipc_logging | minidump 依赖 debug_symbol 与 smem，IPC 依赖 minidump |
| 资源管理 | crm、qcom_rpmh | CRM 使用 IPC，RPMh 使用 cmd-db、CRM 和 IPC |
| 互连 | icc-bcm-voter、icc-rpmh、qnoc-pineapple | 覆盖 BCM 投票、socinfo、icc-debug、cmd-db 和 qnoc-qos |
| 公共时钟 | clk-qcom、clk-dummy、clk-rpmh | clk-qcom 使用 CRM、gdsc-regulator、icc-clk，clk-rpmh 使用 cmd-db 和 qcom_rpmh |
| 控制器 | gcc-pineapple、tcsrcc-pineapple、camcc-pineapple、videocc-pineapple、gpucc-pineapple、dispcc-pineapple、debugcc-pineapple | 七个控制器均使用 clk-qcom，debugcc 另用 clk-dummy |

41 个源文件按四组头文件独立预检，736 条位码导入全部有来源，导出 218 个。原厂未选择 QCOM_MINIDUMP_CLK，clk_debug_register_minidump 只在该条件下定义。验证器同时检查配置和实际导出。clk-dummy 是高通时钟目录中由 COMMON_CLK_QCOM 选中的原有驱动。

build10 的两个顶层目标一次通过，耗时 193.406 秒，命中 529 个缓存动作，执行 206 个动作。正式仓库路径再次分析执行 0 个动作。24 项配置与 6 项默认或联动值通过核对。原内核 Image、vmlinux、Module.symvers 的 SHA-256 保持不变。复核了上批归档与原有 44 个模块，均逐字节一致。

| 核验项 | 结果 |
|---|---|
| ARM64 模块 | 62 个，全部未签名 |
| 导入版本、跨模块引用、导出 | 2,501 条 CRC 一致，其中 273 条跨模块，641 个导出 |
| 实际 kCFI 间接调用 | 共 52 处。本批增加 14 个 probe、3 个 remove 和 6 个调度或诊断回调 |
| 依赖与测试 | 62 行 modules.dep，隔离 depmod 无诊断，58 个单元测试通过 |
| EX01 对照 | 144 个早期名称中有 54 个同名模块，本批新增 17 个同名项。尚待核对国行实装、加载顺序和容量 |

## 时间戳与任务栈

[WALT 注册](../../tools/sm8650/patches/walt-minidump.patch)只在 stop_machine 成功且调度器已启用时发布容量、结构大小和两个字段偏移。[日志端](../../tools/sm8650/patches/minidump-probe.patch)使用未修改的 ACK task.h，核对容量与布局后通过 release/acquire 发布就绪状态。就绪前输出 unavailable。接口不保存任务或调用方指针。WALT 仍需确认实际任务附加区至少 464 字节，配置中的 1,280 字节上限不能证明已为每个任务分配空间。

- 调度和日志侧独立编译得到 task_struct 为 4,736 字节，walt_task_struct 为 464 字节，入队和睡眠时间戳偏移分别为 240 和 216。WALT 位码声明与 minidump.ko 的注册函数类型均为 0xc221ba6a。该项属于直接调用原型核对，单独统计。
- 日志遍历任务时持有 RCU 读锁。两套厂商 Kconfig 默认启用的内核任务栈诊断已纳入预检。通过 stack_trace_save_tsk 在回溯期间持有任务栈引用。SMEM 通道、200 个条目、16 个 IPC 缓冲区以及 DMA、ftrace、pstore 诊断保留。未读出真实诊断数据。
- [主机用例](../../tools/sm8650/timestamp_cases.c)覆盖初始化顺序、初始化失败、容量不足、偏移不符和实际读值。WALT 的四组调度候选与三组诊断候选没有循环依赖。运行时还要核验 panic 路径和常驻策略，特别是回调注册后的生命周期。未验证卸载或重载。

## UFS 实际提供方

[主控候选](ufs-probe.md)的 6 个对象经 LLVM 联合链接。[新增检查](../../tools/sm8650/ufs_link_probe.py)只从现有内核及模块符号表建立提供方集合。此轮未对主控做最终 modpost，后续隔离 Kbuild 的 296 条导入见[联合验证](core-abi.md)。

| 提供方范围 | 有来源的导入 | 仍缺 |
|---|---:|---|
| 仅本次实际产物 | 288 / 291 | sched_set_boost、ufshcd_query_flag_ext、ufshcd_set_variant_ioctl |
| 原联合预检，包含 WALT 的 boost.c 位码 | 289 / 291 | ufshcd_query_flag_ext、ufshcd_set_variant_ioctl |

实际匹配包括内核的 265 项与 9 个厂商模块的 23 项。230 个内核函数和 23 个模块函数的入口类型字与调用侧声明一致。另有 28 个数据符号只核对名称。四个字符串汇编入口、两处用户复制汇编入口及缺少声明类型元数据的 bcmp 只检查直接调用。以上不计入实际的 52 处间接调用。

## 严格 KMI 预检

[清单复核](../../tools/sm8650/kmi_review.py)使用固定 Kleaf 的 process_symbols.py 和 flatten_symbol_list.py。30 份 AArch64 输入还原的 10,113 项原始清单与已构建清单逐字节一致。

| 来源 | 模块直接缺少的符号 |
|---|---|
| ACK 中已定义且有导出宏，当前裁剪结果未导出 | gunyah_rm_register_platform_ops、gunyah_rm_unregister_platform_ops、__tracepoint_android_rvh_place_entity、sysctl_sched_latency |
| 仅临时补丁中有实现及导出 | __tracepoint_android_vh_account_process_tick_gran、android_task_vendor_data_size、ufshcd_query_flag_ext、ufshcd_set_variant_ioctl |

仅将这 8 项加入临时列表会被 Kleaf 拒绝。两个跟踪点还分别需要 __traceiter_android_rvh_place_entity 与 __traceiter_android_vh_account_process_tick_gran，便于 ABI 工具跟踪回调原型。临时试验共增 10 项、删除 0 项，得到 10,123 项。只通过了清单配对、禁用符号和合并检查。没有修改 ACK、正式清单、abi.stg 或启动参数，未重新构建内核。仍需审查接口必要性、合并核心改动、生成 ABI 差异并复核真实导出和可信加载。sched_set_boost 来自 WALT，不列入内核新增导出。

## 复现步骤

沿用[存储](storage.md)和 [IOMMU](iommu.md)的固定输入、脚本目录、已有 GKI 缓存和构建数组。下载和 Git 拉取经代理。以下预检使用本地源码。

```bash
export GIT_NO_LAZY_FETCH=1
cd "$scripts"
inputs=("$root" "$bin" "$msm61" "$vendor" "$houji")
python3 -B minidump_probe.py --cases --require-kmi "${inputs[@]}"
python3 -B fabric_ddk.py "${inputs[@]}"
cd "$root"
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_fabric)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
# 需要生成模块时执行一次
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
cd "$scripts"
python3 -B verify_gunyah.py --fabric "$root" "$bin"
python3 -B check_callbacks.py --fabric "$root" "$bin"
python3 -B kmi_review.py "$root" "$bin"
python3 -B check_sched_cases.py "$root" "$msm61" "$vendor" "$houji"
python3 -B -m unittest test_ufs_link_probe test_iommu_probe test_storage_providers test_ufs_host_probe test_ufs_probe test_sched_probe test_check_callbacks test_verify_gunyah
```

下列三个命令分别运行。当前严格检查均预期报告缺失导出并返回 1，须检查具体符号。

```bash
python3 -B sched_probe.py --require-kmi "${inputs[@]}"
python3 -B ufs_host_probe.py --cases --require-kmi "${inputs[@]}"
python3 -B ufs_link_probe.py --require-kmi "${inputs[@]}"
```
