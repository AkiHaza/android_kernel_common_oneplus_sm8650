# 一加 12 国行实机与单 boot 兼容性

**交付目标是只替换 boot。** 维持当前 init_boot、vendor_boot、dtbo、vendor_dlkm、system_dlkm、vendor、系统、vbmeta 和用户数据。任何需要另刷分区的做法都不满足验收。当前为 M1，真机证据来自 6.1，6.18 只在主机上检查。没有可刷镜像。

[逐模块清单](pjd110-boot.tsv) · [厂商跨阶段依赖](pjd110-cross-stage.tsv) · [6.18 系统模块](pjd110-system.tsv) · [原厂镜像](pjd110.md) · [源码缺口](pjd110-source-review.md)

## 2027-01-01 只读基线

设备为 PJD110 / OP5929L1，ColorOS 16.0.10.501(CN01)，Android 16，安全补丁 2026-08-01。使用已有 root 会话，SELinux 为 Enforcing。运行 `6.1.141-android14-11-o-g659d588fa0da`，4 KiB，配置解压摘要与原厂一致。系统已完成启动。没有重启、写分区、改变设置、调温或装卸模块。设备序列号、原始采样和修改后分区的摘要均不入库。

| 取证范围 | 结果 | 解释 |
|---|---|---|
| 活动槽 boot、vendor_boot、dtbo | 分别为 192、192、24 MiB，SHA-256 均匹配 | boot v4 的 ramdisk 为空。不能假设向 boot 填入普通 ramdisk 后引导器会采用它 |
| init_boot | 8 MiB，SHA-256 与原厂不同 | 保留当前内容。不能据此判定差异成因，也不能用本次观测替代未修改 init_boot 的验收 |
| 两个 DLKM | vendor 48721920 字节，system 14553088 字节。两个逻辑分区与国行镜像摘要相同 | 两者均以只读 EROFS 挂载。另对比 433 + 60 个模块文件以及 20 个索引和清单文件，全部匹配 |
| 选树与存储 | SoC 557 v2.0，项目 22825，PCB 40，DTB 2，DTBO 5 | 与[合并表](pjd110-dt.tsv)唯一对应。引导设备为 1d84000.ufshc。已挂载 F2FS 带 inlinecrypt，6.18 的密钥使用和解锁仍待验证 |
| 调度 | policy0、2、5、7 分别覆盖 CPU 0–1、2–4、5–6、7 | 均为 qcom-cpufreq-hw 和 UAG。WALT 被 UAG、UFS、热暂停及 rmnet_shs 等持有。后续须验证调频、暂停和调度扩展 |
| 温控 | 3 个 TSENS 控制器、2 个 BCL 设备已绑定。两组分别可见 6 条 IRQ 记录 | IBAT 阈值 10000、11500。vbat 被动阈值为 2790、2600、2300。未触发保护测试 |
| CPU 温控 | [39 条映射](pjd110-cooling.tsv)的名称、阈值和回差全部命中，实机有 40 条绑定 | pm8550vs_e_tz 的 95000 / 0 同时关联两个 thermal-pause-1C 实例。记录重复，6.18 保留防重复注册逻辑。未确定根因 |

## 原厂脚本怎样选模块

在 PID 1 的根目录核对两个模块符号链接、两个 modules.load、init.qti.kernel.rc、nicmd.rc 和两个 modprobe 脚本。文件摘要与国行镜像相符。并行加载属性为 true。`ro.vendor.qti.load_dlkm.service` 为空，gki.modprobe 和 vendor.modprobe 均为 stopped，load_dlkm 状态为空，vendor.all.modules.ready 为 1。这些证据与原厂 oneshot 脚本分支一致。没有启动全程日志，无法证明每次调用及完成顺序。

| 范围 | 选取方法 | 清单或硬依赖 | 采样时已加载 |
|---|---|---:|---:|
| 普通首阶段 | 143 个请求加 1 项传递依赖 | 144 | 144 |
| system | 60 项中过滤 zram、zsmalloc、kheaders 和 3 个 CAN 模块 | 54 | 54 |
| vendor | 588 行去重为 433 项，过滤 ipclite_test、llcc_perfmon 和 qca_cld3_qca6750 | 430 | 428 |
| 并集 | oplus_bsp_dfr_shutdown_speed 同时计入首阶段和 vendor | 627 | 625 |

`/proc/modules` 有 627 行，其中 625 个原厂名称在 sysfs 的 GNU Build ID 记录与对应 ELF 一致，另有两项在国行清单之外。脚本推算的 627 个名称与实际的 627 行范围不同。oplus_secure_guard_new 与 qca_cld3_peach 有请求但本次未见常驻。不能据此推断加载失败、卸载原因或允许删除。234 个原厂模块可见至少一个驱动设备链接。没有绑定链接的模块仍可能提供函数、通知链或用户空间接口。

- 47 个未移植的早期名称全部常驻。12 个可见绑定，13 个有驱动但未见绑定，22 个未见模块驱动链接。pinctrl_pineapple 绑定 f000000.pinctrl，qcom_tlmm_vm_irqchip 未见于动态清单和 sysfs。不能单凭缺席认定内建。
- [18 个源码待核模块](pjd110-source-review.tsv)全部常驻。oplus_network_kernel_state_monitor 绑定 soc:oplus_kernel_state_monitor，ubwcp 绑定主设备及两个上下文。qbt_handler 和 nt36xxx-i2c 已注册驱动，未见绑定。实际可见 oplus_bsp_uff_fp_driver 的 fingerprint_dev 和 oplus_bsp_synaptics_tcm2 的 spi0.0。功能仍需单独测试。
- 15 个网络与蜂窝组件的同版一加源码仍未定位。优先寻找 `vendor/oplus/kernel/network/` 中的 kernel_state_monitor 实现、构建声明和 QMI 接口。现有 6.1 二进制可作对照，尚未证明必须额外获取某个闭源文件。

## 单 boot 要解决的加载路径

636 份原厂 ELF 的 `module_layout` CRC 均为 `0xea759d7f`，6.18.70 的 GKI 与隔离核心均为 `0xee9c6aa0`。固定 ACK 的 `kernel/module/main.c` 调用 `check_modstruct_version`，`kernel/module/version.c` 通过 `check_version` 比较模块布局。另有 626 份在其他同名内核导入上出现 CRC 差异。旧文件不能直接复用。保留版本校验、CFI、模块签名保护、SELinux 和硬件加密。

1. **首阶段**。boot 需要携带匹配的 6.18 实现和依赖索引。固定 ACK 的 `init/initramfs.c` 先展开内置内容，再展开外部 ramdisk。初步设计使用独立版本目录，仍需证明原厂 init 会命中该目录，且恢复模式不会回落到 6.1 文件。当前 GKI 的 CONFIG_INITRAMFS_SOURCE 为空。
2. **系统加载**。原厂脚本访问 `/system_dlkm/lib/modules/*/modules.load`。只增加一个并列版本目录会让通配符命中两份文件。必须验证服务所见的树只有一份可用清单，首项 gzvm 通过后才会启动后续请求。
3. **厂商加载**。先查 `/vendor_dlkm/lib/modules`，再查 `/vendor/lib/modules`，真机后者指向前者。首项 msm_sysstats 必须能同步加载。脚本等待其他并行子进程后会设置 ready，不能把这个属性单独当成成功证据。
4. **后续重载**。nicmd.rc 从 `/vendor/lib/modules` 装卸 rmnet_shs、rmnet_perf、rmnet_offload。一次性预加载无法证明后续重开成功。要在原厂脚本、挂载命名空间和文件标签下验证重载、Wi-Fi、USB 和休眠恢复，不写持久分区，不伪造就绪状态。

[跨阶段表](pjd110-cross-stage.tsv)按国行 ELF 符号名和 CRC 确认模块提供方，按过滤后的请求消解重复提供方，再减去厂商 modules.dep 各自列出的依赖。179 个厂商请求还需要 53 个外部模块，合计 326 对关系、758 条导入。51 个提供方在首阶段，另两个为系统的 rfkill、libarc4。原厂 zsmalloc 与一加实现有 10 个相同导出，系统屏蔽规则保留一加实现。

- msm_sysstats 的 vendor 索引为空，原厂 ELF 引用 qcom_dma_heaps 的 qcom_is_dma_buf_file。ramdisk 索引为它列出 10 项依赖。优先核对 mem_buf_dev、oplus_bsp_mm_osvelte 和 qcom_dma_heaps，再接 msm_sysstats 与看门狗。固定 SoC 树和 MSM 树均有 kernel/msm_sysstats.c。
- rmnet_shs 还调用 WALT 的 walt_get_cpus_taken 和 walt_get_cpus_in_state1，当前调度候选有这两个导出名。厂商 qmi_helpers 之外，网络状态监控还需早期 qcom_ipc_logging 的 ipc_log_context_create。以上均须用最终 6.18 依赖图复核。

## 主机验证与限制

[系统侧](pjd110-system.tsv)复用已有 4 KiB GKI 缓存。54 个系统请求中 53 个同名，原厂 kernel/net/tipc/diag.ko 映射为 tipc_diag.ko。新树 net/tipc/Makefile 仍由 diag.o 构建，别名和 tipc 依赖相同。mac802154 新增 crc-ccitt，hci_uart 新增 pwrseq-core。将两者作为依赖保留，不增加显式请求。检查版本、ELF 未定义符号、导出、CRC、直接依赖、依赖展开和 PKCS#7 元数据。未验证设备信任链。

| 主机集合 | 结果 | 原始字节 | 按文件名拼接后 LZ4 -1 字节 |
|---|---|---:|---:|
| 56 个系统文件 | 3514 条 CRC 匹配，其中 349 条跨模块，独立 depmod 无诊断 | 5912424 | 2397700 |
| 加 106 个设备文件 | 合并 162 项，depmod 无诊断，两个原依赖集合均未改变 | 34922264 | 17179528 |

表中 device_candidate_name 只统计 106 个设备文件，其中 105 个与常驻原厂模块同名，另有新增的 icc-clk。系统侧单列。原厂早期 97/144 同名，47 项待处理。同名覆盖率不能推算为开机成功率。载荷没有包含完整厂商功能、索引、CPIO、签名开销和峰值内存。目标 Image 现有 44009984 字节，boot 容量以外还需确认引导器限制。两套内核基底、十项 ABI 扩展、SELinux 下的二阶段路径、签名和实际启动均待解决。

## 复查方法

只在已授权、已有 root 的该版本设备使用。下面的变量沿用[国行盘点](pjd110.md)。`adb` 指向主机客户端，`transport` 是当次连接的 transport_id。`private` 为仓库外新建的私有目录，`symvers` 为 6.18 隔离核心的 Module.symvers，`report` 为尚不存在的输出目录。离线重放直接使用已有 live 文件即可。

```sh
umask 077
"$adb" -t "$transport" shell sh -s < tools/sm8650/pjd110_live.sh > "$private/live"
python3 -B tools/sm8650/pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" \
  --lz4 "$lz4" --baseline "$private/live" --target-symvers "$symvers" --report "$report"
python3 -B -m unittest discover -s tools/sm8650 -p 'test_*.py'
```

[采集脚本](../../tools/sm8650/pjd110_live.sh)只向标准输出写入选定证据。校验工具不调用 ADB，也不执行原厂脚本。保留 live 在本地，公开表仅包含原厂文件名、符号、路径、计数和标记。额外核对的 493 个文件摘要、IRQ 和具体设备链接来自本次单独只读采样。live 中使用整分区哈希、Build ID 和设备链接计数进行复核。
