# 一加 12 模块和镜像对照

本页的数字只对应 **CPH2573_16.0.10.501(EX01)**。目标国行 **PJD110_16.0.10.501(CN01)** 的[独立核对结果](pjd110.md)已补齐镜像证据，仍缺实机日志。在同一次 OnePlusOSS 代码同步中列出的型号也可能有不同的选件、固件、模块策略和分区。国行与 EX01 的内核 release 已确认不同。本页不含固件、可执行文件、密钥或设备标识符。

[移植计划](../SM8650-ACK-6.18.md) · [逐模块清单](cph2573-modules.tsv) · [符号复核表](cph2573-symbols.tsv) · [代码依据](sources.md)

## 镜像证据

从解包目录的 `my_manifest.img` 读取 `/build.prop`，`ro.build.display.id.show` 为 `CPH2573_16.0.10.501(EX01)`。`vendor.img` 的 `ro.board.platform` 为 `pineapple`。下表的文件长度包含填充，AVB 原始长度取文件末尾 64 字节的 `AVBf` 页脚。两者都不能独立证明实机分区上限，动态分区尤其要核对 super 元数据和分组余量。

| EX01 文件 | 文件字节数 | 页脚 original_image_size | 解析结果 |
|---|---:|---:|---|
| boot.img | 201326592 | 35700736 | v4，内核 35695104 字节，ramdisk 为 0 |
| init_boot.img | 8388608 | 2396160 | v4，通用 ramdisk 2389724 字节 |
| vendor_boot.img | 201326592 | 22560768 | v4，页对齐 4096，单个 PLATFORM 片段 18522431 字节，DTB 4018911 字节，bootconfig 201 字节 |
| dtbo.img | 25165824 | 6683846 | 12 项，逐项核对 FDT 根属性 |
| vendor_dlkm.img | 48721920 | 47726592 | EROFS，模块位于 `lib/modules` |
| system_dlkm.img | 14553088 | 14192640 | EROFS，版本目录与 flatten 目录分开计数 |

从 ARM64 Image 中读得 `6.1.141-android14-11-o-g9bf0b7a7c4cb`。内嵌配置含 `ARM64_4K_PAGES=y`、`PREEMPT=y`、`LTO_NONE=y`、`CFI_CLANG=y`、`MODVERSIONS=y`、`DM_VERITY=y` 及 C Binder。576 个厂商模块的 vermagic 首字段有 530 个 `6.1.141-android14-11-o-g5de16d278e6c`、46 个 `6.1.141-android14-11-g5de16d278e6c`。GKI 模块 60 个与 Image 的 release 对应。厂商和 GKI 使用不同提交，不能只比版本串，也不能把开源同步提交认成量产构建提交。

DTBO 含 22825、22877 两种 `oplus,project-id`，各 6 项。两种 SoC 修订值 65536 和 131072 各配三组 `oplus,hw-id`，分别为 (8,9)、(24,16)、(40,25,32,33)。两个项目均见 `qcom,msm-id` 557 和 577。国行须以 /proc/device-tree、原厂索引和项目号匹配，不能由机型名推算索引。参照 [22825](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/oplus/waffle-22825-pineapple-overlay.dts) 与 [22877](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/oplus/waffle-22877-pineapple-overlay.dts)，后者另含充电覆盖文件。

## 为什么先核对加载顺序

1. 从 vendor ramdisk 解出 484 个模块。普通启动 `modules.load` 有 143 个唯一名称。恢复模式 457 行、456 个唯一名称。普通启动按同目录 `modules.dep` 递归补齐为 **144**，新增 `oplus_bsp_dfr_shutdown_speed.ko`，被 `oplus_bsp_dfr_reboot_speed.ko` 依赖。该边同时见 [源树中 DFR 的模块定义](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/kernel/boot/oplus_phoenix/oplus_local_modules.bzl#L21-L36)。143 项中有 141 项与 [MSM 清单](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/modules.list.msm.pineapple) 同名，额外两项是 `qrtr-gunyah.ko` 和 `oplus_mdmfeature.ko`。后者见 [radio 构建文件](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/hardware/radio/kernel/oplus_local_modules.bzl#L18-L24)。
2. **144 只含硬依赖**。`modules.softdep` 中 `sched_penalty` 还列出 post 依赖 `msm_performance`，其文件存在于 ramdisk。`pinctrl_pineapple` 的 pre 依赖 `qcom_tlmm_vm_irqchip` 在该片段中未找到同名独立文件。要核实内建、别名、条件配置与加载器行为，再确定最终早期清单。
3. `vendor_dlkm` 中有 433 个模块，`modules.load` 有 588 行、433 个唯一名称，其中 341 个与 ramdisk 同名且逐字节一致。厂商并集为 484 + 433 − 341 = **576**。`system_dlkm` 两套路径下各有 60 个文件，逐名内容一致，独立计 **60**。总计 **636**。这包含其他板型候选和被屏蔽项，无法用来替代 `/proc/modules`。
4. `vendor_boot` 的 `fstab.qcom` 对两个 DLKM 都列出 logical、slotselect、first_stage_mount 和 AVB。`vendor/etc/init/hw/init.qti.kernel.rc` 第 34–39 行按 `ro.vendor.qti.load_dlkm.service` 选择 native 的 `load_dlkm` 或先 `gki.modprobe` 再 `vendor.modprobe`。第 63 行及 `init.target.rc` 第 167 行等待 `vendor.all.modules.ready=1`。必须实测国行 property 和实际走的路径。
5. EX01 脚本路径下，`vendor/bin/system_dlkm_modprobe.sh` 第 26 行过滤 zram、zsmalloc 和屏蔽名单。`vendor/bin/vendor_modprobe.sh` 第 48–85 行按工厂模式和 SoC 增减屏蔽项，保序去重，先试首项，再并行处理其他模块，等待后发布 ready。**ready 值不能证明每个模块成功**。`vendor/etc/init/nicmd.rc` 第 27–48 行会按需卸载和重载 rmnet，启动后也必须能从正确位置再次加载。
6. `oplus_bsp_hybridswap_zram.ko` 的依赖明确指向 `oplus_bsp_zsmalloc.ko`。后者与系统 `zsmalloc.ko` 都提供 `zs_malloc` 等符号。保留厂商选型和系统屏蔽语义，防止双重导出。`btpower`、`cfg80211` 依赖系统 rfkill，`mac80211` 依赖 libarc4。把 6.18 的这些依赖纳入同一张图，不能留下旧系统模块补位。

## 子系统盘点

每个 basename 分到一个主类别，便于分批审阅。板级时钟在对应功能类别下，GKI 单列。早期与 vendor 两列相交一项，即上述 shutdown_speed。MSM 列是与 [pineapple.bzl](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/pineapple.bzl) 默认集合的精确文件名交集。参考目录以 [一加 16 SoC](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8975/tree/0e4693b7b87268a642ba1f36e2bc63b93612daf4/drivers) 的 Q、[一加 16 厂商树](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8975/tree/b1a6ffbfd3a9feebc904fcbfbfd1226d2cd2b437/vendor) 的 V、[小米 14 同平台](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/README.md) 的 H 表示，V 的高通简写以 vendor/qcom/opensource 为前缀，其他路径以各仓库根为准。候选实现需要逐项比对硬件版本。

| 主类别 | 唯一名 | 早期硬依赖集 | vendor_dlkm | MSM | 6.18 对照入口与核对点 |
|---|---:|---:|---:|---:|---|
| GKI | 60 | 0 | 0 | 0 | ACK gki/aarch64、modules.bzl，查 rfkill、libarc4 及屏蔽名单 |
| 触控与按键 | 43 | 0 | 43 | 3 | V vendor/oplus/kernel/tp 和 touchpanel，核 HBP、S3910 及三段键 |
| 指纹与近场通信 | 7 | 0 | 7 | 2 | V vendor/oplus/secure/biometrics、vendor/nxp、vendor/st，核面板 HBM 与 NFC 路由 |
| 马达与触觉 | 8 | 0 | 8 | 7 | V vendor/oplus/kernel/vibrator，另比 cape 的 haptics-6.18，辨认实际马达 |
| 传感器与红外 | 5 | 0 | 5 | 0 | V vendor/oplus/sensor 与原板 sensor DTS，核 SSC、红外及唤醒 |
| 相机 | 6 | 2 | 4 | 5 | V vendor/qcom/opensource/camera-kernel，保留本机模组、OIS、供电和固件 |
| 显示与图像 | 16 | 2 | 14 | 14 | V vendor/qcom/opensource/display-drivers，核 DRM、DSI、Iris 7 和背光 |
| GPU、视频与同步 | 16 | 2 | 14 | 5 | V graphics-kernel、video-driver、mm-drivers、synx-kernel，核 KGSL、DMA fence 和视频元数据 |
| Wi-Fi 与蓝牙 | 17 | 0 | 17 | 2 | V wlan/platform、qcacld-3.0、bt-kernel，核芯片选择和回调签名 |
| 蜂窝与网络 | 57 | 4 | 53 | 10 | V dataipa、datarmnet、datarmnet-ext、vendor/oplus/kernel/network，核多卡、IMS 和热重载 |
| 安全与可信执行 | 21 | 5 | 16 | 9 | Q drivers/ufs/host 与 V securemsm-kernel，核 SCM、内联加密和 TEE 客户端 |
| 音频与 DSP | 52 | 0 | 52 | 8 | V audio-kernel、dsp-kernel、vendor/oplus/kernel/audio，核 codec、功放和远端服务 |
| CPU 调度、频率与 IPC | 52 | 25 | 27 | 42 | Q kernel/sched/walt、V vendor/oplus/kernel/cpu、ipc，核 hooks、帧调度及 Binder |
| 内存与 IOMMU | 33 | 10 | 23 | 17 | H 0001、Q drivers/iommu、V vendor/oplus/kernel/mm，核失效范围及 zsmalloc 所有者 |
| 充电、温控与供电 | 54 | 19 | 35 | 50 | V vendor/oplus/kernel/charger/v2 与 Q drivers/regulator，核充电状态、限流和休眠 |
| 存储、USB 与总线 | 42 | 8 | 34 | 42 | Q drivers/ufs/host、drivers/phy/qualcomm，H 同平台外设，核 UFS、USB 和 PCIe |
| 时钟、互连与引脚 | 29 | 23 | 6 | 29 | Q drivers/clk/qcom、drivers/interconnect/qcom、drivers/pinctrl/qcom，按板级 ID 匹配 |
| 启动、诊断与稳定性 | 90 | 28 | 63 | 66 | V vendor/oplus/kernel/boot 与 dfr，保留复位、日志和异常重启路径 |
| 虚拟化、共享平台与其他 | 28 | 16 | 12 | 28 | Q drivers/soc/qcom，加 H Gunyah、SMEM 及启动依赖核对 |
| 合计 | 636 | 144 | 433 | 339 | 包含 60 个 GKI 名称 |

## 复核清单的读法

- [模块表](cph2573-modules.tsv) 每行一个名称。三个存放位置列与 `hard_closure` 用 1 表示存在，`first_index`、`vendor_indices`、`recovery_indices`、`system_index` 是原始清单中从 1 开始的序号，保留重复项。`bytes` 为单份文件大小。`review_count` 是下述静态差集大小。名称保留连字符，实际校验时还要查 ELF 内部名称、别名和连字符归一化冲突。
- `pineapple.bzl` 的默认表含 340 项，其中 339 项出现在样本。唯一未命中项是 `qti_battery_charger.ko`。另有测试注入 1 项、consolidate 附加 10 项，均未计入默认集。`source_hint` 在该类中表示旧构建输出相对路径，个别路径要由构建脚本链接。
- 其余 237 个厂商名称中，214 个在本地 vendor 下的 `.bzl`、`BUILD.bazel`、`Kbuild`、`Makefile` 或 `.mk` 中命中同名单词。`build token` 只作候选，可能来自依赖项、注释或别的机型。3 个 WLAN 名称由 [芯片选择表和输出格式](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/qcom/opensource/wlan/qcacld-3.0/wlan_qcacld3_modules.bzl#L2250) 动态生成，2 个触控名称见 [MSM Makefile](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/input/touchscreen/Makefile)。两者在样本 GKI 配置中未启用，仍须核实实际外置来源。
- 另有 **18 个 unresolved**，包括 14 个 `oplus_network_*`、`oplus_icc_mcu`、`ubwcp`、`qbt_handler`、`nt36xxx-i2c`。它们均在对照版 vendor 清单中，未进入 144 项硬依赖集。先用国行 DT、实装列表、加载日志和 HAL 访问决定优先级，再找对应发布源码。未定位不能视为可删，缺少必需源码会阻塞对应功能验收。`GKI` 路径来自 stock 的版本目录，须查 6.18 是继续出模块、内建还是已替代。
- [符号表](cph2573-symbols.tsv) 由每个模块的 `modprobe --show-modversions` 取得导入，减去样本全部 `modprobe --show-exports` 提供的名称，再减去目标 ACK [arm64 符号清单](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/gki/aarch64/symbols/) 的 30 个文件中单独占一行的符号名并集（10113 项）。表中用户数按模块去重，`early_users` 是 `vendor_users` 的子集。576 个厂商模块的 5068 个不同导入中，3206 个没有样本模块提供，251 个还需复核。早期 144 项有 1918 个不同导入，其中 1476 个无模块提供，110 个需复核。含系统模块后共有 270 个需复核。这里的“复核”包括会随头文件和编译器改变的内联实现、已改名接口以及未列出的钩子，不能据此直接增加导出。
- 样本中有提供模块的导入未观察到所有提供者 CRC 均不匹配的情况。它只反映 6.1 样本内部，**没有验证 6.18 CRC 或 kCFI**。优先审阅 `qcom_dma_heaps`（21 项）、`sched-walt`（18）、`oplus_bsp_sched_assist`（18）、`sdhci-msm`（17）。例如 `android_rvh_place_entity` 在 [6.18 头文件](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/trace/hooks/sched.h#211) 仍声明，声明、导出与允许列表要逐层核对。

## 可重复提取

只对镜像副本离线操作。在 WSL 的独立目录内用 AOSP [unpack_bootimg](https://android.googlesource.com/platform/system/tools/mkbootimg/+/refs/heads/main/unpack_bootimg.py)读取 v4 头及 vendor ramdisk table，按片段的压缩格式解出 newc 条目，保留原路径，拒绝越界或重名覆盖。对照样本只有一个 LZ4 片段。以 `fsck.erofs --extract=目录 --no-preserve 镜像` 读取两个 DLKM，`dump.erofs --cat --path=/build.prop my_manifest.img` 确认区域版本，选取 init 目录时用 `fsck.erofs --path=/etc/init --extract=目录 --no-preserve vendor.img`。按以上字段保留每行序号、位置和硬依赖，再将国行结果按 basename 全外连接，分别列出新增、删除、阶段变化和依赖提供者变化。

以下 SHA-256 仅用于辨认本次 EX01 输入。

```text
3398a76de46626ea72e19eaae7978f5aa3ec28eb96d1bfd80e5bae06e65b18f0  boot.img
0c4fd0d4d2c2339fb53bb9633dbff17b5c8a29c0416af251d82478997b7329dc  vendor_boot.img
1177216a5aa896e676839e8804d65595e64d4d532979ddc16482b6ad7ba8f1ad  dtbo.img
506d5166e8a245581a8f12116f48816947f3e4e9c8c8a7ec5660924f26f815a2  vendor_dlkm.img
40ae04ccbad81e5c5d2383b15cf733a200406366632e555018e74e8b8661496f  system_dlkm.img
```
