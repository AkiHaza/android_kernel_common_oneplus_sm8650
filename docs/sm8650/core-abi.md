# 一加 12 的核心 ABI 与六个候选模块

**状态为 M1 隔离验证。** 本批使用 [4 KiB GKI 和 62 个 DDK 模块](fabric.md)。后续[电源与中断验证](power.md)扩展到 82 个 DDK，保留原 68 项联合检查入口。本轮在私有目录生成 6 个未签名的 Kbuild 模块，只能与候选核心对应。没有生成可启动内核、修改 ACK 正式清单或批准 ABI 变更。设备选型和启动顺序见 [PJD110 国行核对](pjd110.md)。

## 任务空间和核心对象

原版 ACK 的动态 task_struct 额外空间默认为 0，上限为 1280 字节。arm64 的 setup_arch 会先解析早期参数，随后才进入 setup_boot_config。国行镜像内已检查的位置未提供 android_arch_task_struct_size。不能依靠往普通 bootconfig 写入此项来保证分配。

[waffle 预检补丁](../../tools/sm8650/patches/waffle-task-default.patch)只应用于临时副本。按当前布局为 4736 字节本体加 464 字节 WALT 数据请求 5200 字节，未计分配器对齐。有效的早期命令行仍可覆盖默认值。init_task 使用单独的 vendor_data_pad，普通任务从 p + 1 取尾部，在 dup_task_struct 钩子前清零。创建任务缓存时记录额外请求长度，WALT 在注册前检查实际容量，不足时返回 -ENOSPC。task_group 的 32 字节预留区内，WALT 使用前 12 字节，Sched Assist 指针位于偏移 24。其他使用者的执行顺序、生命周期和内存开销还需验证。

[核心对象检查](../../tools/sm8650/core_probe.py)使用单独的 android_task_data.h，避免改动有 3215 个缓存依赖的 sched/task.h。按现有命令记录选出 12 个调度钩子头依赖、6 个 UFS 私有头依赖、init/main.o 和 Gunyah 平台钩子，共 20 项。按原始参数重放，保留 AFDO、kCFI、DWARF5、zstd、-Werror 和稳定 DWARF 版本生成。876 条既有裁剪前 CRC 无变化，其中 585 条与内核实际导出表直接匹配。

## 导出与 ABI

[隔离链接](../../tools/sm8650/core_abi.py)复用 3002 个未变对象及 112 个原 GKI 模块。独立复制 thin archive，检查缓存的链接及 modpost 命令。保留严格符号裁剪、受保护模块列表和版本检查。新对象的版本记录从实际导出和 DWARF 重新生成。原有 Module.symvers 的 10444 行完整保留，候选为 10454 行。verify_ksymtab.py 通过，额外的静态调用键已裁剪。

| 新列入的 GPL 导出 | 实测 CRC | 用途 |
|---|---|---|
| __traceiter_android_rvh_place_entity | 0x8ad5a596 | 跟踪点配对 |
| __traceiter_android_vh_account_process_tick_gran | 0x1a3443b8 | 跟踪点配对 |
| __tracepoint_android_rvh_place_entity | 0x57962c48 | Sched Assist 和 EAS |
| __tracepoint_android_vh_account_process_tick_gran | 0x57962c48 | Sched Assist |
| android_task_vendor_data_size | 0xd2c7d4a1 | WALT |
| gunyah_rm_register_platform_ops | 0x9deaa767 | Gunyah 平台注册 |
| gunyah_rm_unregister_platform_ops | 0x586fa665 | Gunyah 平台注销 |
| sysctl_sched_latency | 0xf296206e | Sched Assist |
| ufshcd_query_flag_ext | 0x704fa5ad | 一加 UFS 扩展 |
| ufshcd_set_variant_ioctl | 0x07115954 | UFS 主控 |

首次链接的 ELF 仅用于提取类型和构造 BTF，未走完最终 kallsyms 链接流程。STG 过滤以含节名的合并清单为输入。初次误用扁平列表时得到空接口集，该结果已作废。重新从原 GKI 和候选 ELF 分别提取，按原清单过滤，两份 10113 项结果均与固定 ACK 的 gki/aarch64/abi.stg 逐字节相同。SHA-256 为 `72861523c3fd709fb422ac6b125ca0da1d15d233ac9938b7fa82a03e0612392b`。

**扩展清单有 10123 项，严格 stgdiff 返回 4。** [实际差异](../../tools/sm8650/core-abi.expected)为新增 7 个函数、3 个变量。预检要求返回该差异并逐项对比原型，缺失、额外或其他变化均会失败。扩展 STG 的 SHA-256 为 `9aa3377e76193a911c823240a8f3b3ce7c4b52592a59d2fde0936d42ceabb41e`。后续须审阅接口必要性与设备目标的正式 ABI 策略，保持原始 ACK 基线。

## 模块联合验证

[候选模块脚本](../../tools/sm8650/core_modules.py)使用私有 Kbuild 输出、BTF 基底和已构建提供方。56 个源文件共用临时头搜索路径，配置宏按对象设置。正式 DDK 接线还需明确各目标的头依赖。首次 modpost 提示 ufs_qcom 缺描述，补上 MODULE_DESCRIPTION 后仅重编主控对象并重链接。最后以新临时目录重放完整入口，无构建警告。没有新增 Kleaf 请求。

| 模块 | 导入 CRC | 直接模块依赖数 | 国行清单位置 |
|---|---:|---:|---:|
| sched-walt | 333 | 5 | 2 |
| oplus_bsp_sched_assist | 159 | 0 | 5 |
| oplus_bsp_frame_boost | 92 | 2 | 9 |
| oplus_bsp_eas_opt | 39 | 1 | 10 |
| ufs_qcom | 296 | 10 | 117 |
| gunyah_qcom | 10 | 1 | 129 |

六项共 929 条导入、197 项导出，均带 BTF、BTF.base 及常规和扩展版本记录。sched_set_boost 来自完整 WALT，UFS 导入 CRC 为 0x51330f0e。原 GKI 不提供上表新增的内核接口。六个模块没有正式 DDK 的 scmversion。

- 与 62 个既有模块联合进行离线核对，合计 3430 条导入 CRC，其中 323 条跨模块，838 项模块导出。检查 ELF 未定义全局符号、提供方、声明依赖及无环性，隔离 depmod -e -E 无诊断。另核对 18 处候选 kCFI 间接调用，覆盖调度、UFS 和 Gunyah。
- 3107 条内核引用对应 1094 个不同符号。按候选 modpost 的 SYMBOL_FLAGS 与 PROTECT_EXPORT 复核，所有内核引用均在候选允许列表中且未标记为受保护，模块导出未与受保护导出重叠。该检查覆盖符号限制，签名信任、装载路径、SELinux 和运行行为仍需另验。
- 两批模块构建基底不同。不能将这 68 个文件视为同次正式发布，更不能直接混入原厂 6.1 模块。仍需为设备接入正式 Kleaf 目标，处理其余早期模块与软依赖，统一构建后复核 ABI、可信加载、UFS 硬件加密和启动。

## 离线复现

先完成 [fabric 构建](fabric.md#复现步骤)，保留同一份 bazel-bin 和 out/cache/last_build/common。在工作分支的 tools/sm8650 下执行。沿用 root、bin、msm61、vendor、houji 五项固定输入，candidate 为新报告目录。需要 Git、Python 3、readelf、kmod 和工作区预编译工具。运行时使用固定缓存，不同步源码。

```bash
export GIT_NO_LAZY_FETCH=1
inputs=("$root" "$bin" "$msm61" "$vendor" "$houji")
python3 -B -m unittest discover -v
python3 -B check_sched_cases.py "$root" "$msm61" "$vendor" "$houji"
python3 -B check_ufs_cases.py "$root" "$msm61"
python3 -Bu core_abi.py "${inputs[@]}" --report "$candidate" --modules
```

最后一条已包含对象预检，无需重复运行 core_probe.py。只检查 ABI 时省去 --modules。报告包含内核和模块符号表、清单、两份差异、候选 STG、依赖表及六个模块。临时 ELF 和构建基底随后清理。
