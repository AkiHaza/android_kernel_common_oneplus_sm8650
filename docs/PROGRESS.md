# OnePlus 12 SM8650 移植进度

目标为 PJD110 / ColorOS 16.0.10.501(CN01) / 4 KiB ACK 6.18。[移植计划](SM8650-ACK-6.18.md) · [源码和接口证据](sm8650/sources.md) · [国行实装证据](sm8650/pjd110.md) · [核心 ABI 与候选](sm8650/core-abi.md) · [EX01 对照](sm8650/firmware.md)

## 2027-01-01 · 第一批调研

[`7710c2bc4`](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/7710c2bc486cfcab089bf9fa860d5619b1ccbfd2) · docs: plan the PJD110 ColorOS 16 port to ACK 6.18

工作分支为 `work/ack-6.18-sm8650`。原 `6.18` 基线仍为 common `ebdd1643c` 和 modules `c951f93ec`，均对应厂商 6.1 发布。第一批只包含文档和文本清单，未修改内核或驱动，未使用子代理。构建 0 次，设备写入 0 次。

| 项目 | 结论 | 通过依据或剩余条件 |
|---|---|---|
| 代码来源与参考实现 | 已核对 | 两个本地头与官方同批发布匹配，已定位缺少的 MSM 树、Kleaf、ACK 6.18.70 和同 SoC 适配来源。 |
| EX01 交叉检查 | 已完成静态检查 | 从 636 行模块记录还原四份原始加载清单，复核 19 类合计、144 个早期硬依赖及 270 行符号复核表。远端内容已与本地草稿逐文件比对。 |
| 国行实装和容量 | 待核实 | PJD110 16.0.10.501(CN01) 完整镜像或同版本设备只读证据。EX01 不作为国行打包输入。 |
| 6.18 构建与实机 | 未执行 | 需核准工具链及空间、构建依赖、CRC、kCFI、启动和功能。 |

**本批审阅重点**为 [模块表](sm8650/cph2573-modules.tsv) 中的 18 个 unresolved、[符号表](sm8650/cph2573-symbols.tsv) 中早期涉及的 110 项，以及原厂二阶段模块加载和 rmnet 重载能否维持。首阶段 144 项只含硬依赖，仍需核软依赖、别名和屏蔽项。

**下一批**先做国行差异核对、锁定完整 manifest 和设备目标图。优先解决首阶段阻塞，避免先全编 6.1 或其他机型。真机待查项目和只读命令见[计划第 4 节](SM8650-ACK-6.18.md#4-分阶段验收)。

## 2027-01-01 · 首阶段构建来源

[60816e08a](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/60816e08a3eca4665d73afa8b1f32bf2fff3f327) 为 144 个 EX01 首阶段模块建立[来源对照](sm8650/early.md)。静态分析命中 81 个高通 DDK 声明、36 个一加声明、10 个高通源文件和 17 个旧 MSM Makefile 声明。脚本复跑逐字节一致，全部引用的路径及行号已核对。该批未编译、未操作设备、未使用子代理。优先复核 UFS 的条件对象与其他板型的选件，保留原始名称和加载顺序。

## 2027-01-01 · 固定构建环境

[0543d7659](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/0543d7659d5a0d2f39e73275312c6e4549fc4bc8) 增加 [WSL 同步和复现入口](../tools/sm8650/README.md)。36 个 Android 项目按 superproject 固定，另有 3 个高通项目。全部检出后验证 SHA、稀疏目录、链接及 SCM 清单。Bazel 8.7.0、Clang 和 LLD 22.0.2、Rust 1.91.1.p5 可运行。Kleaf 离线查询和依赖分析通过。未使用子代理。未操作手机。

## 2027-01-01 · GKI 和 Gunyah 首批产物

[b2ca2ee46](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/b2ca2ee4666f4f84b7455e1da565eb782f8038cc) 接入 ARM64、doorbell、消息队列三个 Pineapple DDK 模块。审核重点为 gh_msgq_alloc_entry 的文件内可见性、SCM 元数据及与 ACK 的接口边界。详见[构建、修正和验证](sm8650/gunyah.md)。本批未使用子代理。

| 检查 | 结果 |
|---|---|
| 首次联合构建 | 4 KiB ACK 6.18.70 内核和严格 KMI 清单检查通过，gh_msgq 缺失函数原型导致整次请求失败 |
| 增量重试 | 两个顶层目标通过，内核三份主要产物的时间戳和摘要保持一致。累计一次内核全编、一次模块增量 |
| 三个基础模块 | 53 条导入 CRC 全部匹配，23 个导出与源码一致。均未签名，需验证正式加载策略 |
| 一加 12 启动 | 尚缺完整平台、板级模块和 CN01 只读证据。未生成可刷镜像，设备写入 0 次 |

下一步检查 gh_rm_drv、WALT 和早期存储路径。保留共用 GKI 和增量缓存。仍需实机验证固件接口、回调类型、启动和日用功能。

## 2027-01-01 · Gunyah 资源管理器、固件和 CPUSYS

| 提交 | 本批改动和审阅重点 |
|---|---|
| [167812b5d](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/167812b5d6603db8fde2d1340ba047474f020f46) | 接入 SCM、TZMEM、QTEE、secure_buffer 和 MDT。核对固件配置、vmemmap 页寻址和厂商头文件范围 |
| [a84787a29](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/a84787a297468c49f47541e65e30c01b17c11689) | 使用 ACK 的 RM 接口，平衡设备树引用，保留代理调度、IRQ 和内存通知 |
| [464f2f30e](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/464f2f30ef0a9bd226325b61a4314c55c416c46c) | 适配一加 CPUSYS 共享内存。重点检查标签、对端、HW fence 通知顺序及失败回滚 |
| [16f742b0e](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/16f742b0e7ccaa7e12bf39988c08378ec86ea345) | 逐个检查 ELF、版本、CRC、导出提供者和模块间依赖。8 个单元测试通过 |

[构建记录和需真机验证的项目](sm8650/gunyah.md)涵盖本轮两次增量。首轮 gh_irq_lend 在沙箱里缺少相对引用头文件，修正该目标后 12.904 秒通过。没有重编 GKI。14 个未签名模块的 651 条导入全部匹配，含 89 条跨模块导入。另用隔离的 depmod 检查，无诊断。9 个名称在 EX01 的 144 个早期模块中。其余 5 个属于后续加载项。

gunyah_qcom 所需的两个平台钩子未在当前 GKI 导出，需结合其他驱动再评估设备 KMI 需求。WALT 依赖 SMEM、socinfo，原厂另有 sched-penalty 和 Oplus 条件对象。下一步先确认这些依赖以及 UFS、时钟和引脚控制的缺口。国行实装、固件能力、可信加载、开机及日用功能均未验证。没有制作可刷镜像，未使用子代理，未操作手机。

## 2027-01-01 · 平台基础驱动和引脚控制

| 提交 | 改动和审阅重点 |
|---|---|
| [e66433edb](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/e66433edbb6fb8706b51b3f60ce088aa4929a8f6) | SMEM、硬件锁、socinfo 和 IPCC。保留原厂 SoC 名称 |
| [fe3797487](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/fe3797487f3256115d69f9d59232943e96efa3c3) | Pineapple 的 EGPIO、休眠路径、平铺 GPIO 列表和 TLMM 共享回收 |
| [58b01893b](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/58b01893b660cc90467bf398398a0b064444cf43) | 扩展依赖图和配置检查，对照原厂引脚表及基础 DTS |

[构建及复核](sm8650/platform.md)新增 7 个模块，一次增量通过。累计 1 次内核全编、4 次增量。21 个模块的 902 条导入 CRC 匹配，8 个单元测试通过，隔离 depmod 无诊断。EX01 的 144 个早期模块中有 15 个同名。下一步审查 WALT、一加调度扩展及 UFS 启动依赖。国行实际 DT overlay、休眠、VM 重启与共享回收仍需验证。未操作手机、未生成可刷镜像、未使用子代理。

## 2027-01-01 · UFS PHY、sched-penalty 和 kCFI

| 提交 | 改动和审阅重点 |
|---|---|
| [e02e0ca4c](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/e02e0ca4c590f86ccba64bd5915b2f75d5c18e00) | 接入 UFS 通用 PHY 和 Pineapple QMP，恢复双通道原厂标定、均衡和常开电源行为 |
| [27132c1a3](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/27132c1a3f6a6e17ad295a8af16da0244d7a47a1) | 适配一加 sched-penalty 的控制接口、跨 CPU 计时和受限钩子生命周期 |
| [2d6e9b7eb](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/2d6e9b7ebf0b11beade97710358179c78ba5ac85) | 增加 24 模块检查、原厂 UFS 对照和实际二进制间的 kCFI 类型检查 |

[本批说明](sm8650/early-phy-sched.md)含复现命令。一次增量通过，累计一次内核全编、五次模块增量。995 条导入 CRC 和 11 处选定的 kCFI 类型匹配。14 个单元测试通过，隔离 depmod 无诊断。24 个模块均未签名。EX01 同名早期模块 18/144。WALT 和 msm_performance 两个软依赖、UFS 主机及国行实装仍待核实。下一步先核 WALT 的动态任务空间和一加调度扩展。未操作手机、未制作可刷镜像、未使用子代理。

## 2027-01-01 · WALT 与 Frame Boost 静态预检

- [cd436fdc4](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/cd436fdc4d8aae1036237e7098f06d5fadd2d7e5) 加入 WALT 和一加 oem_fair、benchmark 预检。候选任务扩展为 464 字节，默认额外分配为零，必须核对启动时的实际分配。
- [e17b0ef36](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/e17b0ef3672f82cf0278dc1e74d23aadacf6d6aa) 补入 6 个一加 Frame Boost 对象，跟踪到 Sched Assist 和 EAS 的提供方。

[预检记录](sm8650/walt-probe.md)包含 32 个源文件的 LLVM 位码结果、依赖和剩余适配。Sched Assist 的计时钩子及 EAS 的容量共享仍阻塞。两组候选未链接、未计入 24 个模块。没有新增 Kleaf 构建，未使用子代理，未操作设备。下一步先核对可写 ticks、EEVDF 和有效容量，再安排联合增量。

## 2027-01-01 · 一加调度联合预检

| 提交 | 改动和审阅重点 |
|---|---|
| [ff417f721](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/ff417f721ecf015743a4af7ea2d42f857692ee97) | 检查 LLVM 位码中的实际导出标记 |
| [0a56d68f1](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/0a56d68f16b0c86607df5faab7dd4b451578729d) | 补齐 Sched Assist 条件对象，在隔离的 ACK 副本测试 ticks 写回 |
| [c2f7fddc2](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/c2f7fddc2b0594d6d0e14a1ea34f86ea5847c7dc) | 合并 EAS 与 WALT 的容量计算，核对四组模块的导入和提供者 |
| [fe0a9e3d5](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/fe0a9e3d509f502418a959610f22561cdec6f378) | 区分同步唤醒与首次入队，修正容量下限 |
| [eb7fc3192](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/eb7fc3192ba2ba0eaeb03be75dc4c649b3498335) | WALT 注册前核实每个任务实际获得的尾部空间 |
| [0afb98248](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/0afb9824891d79d0ba2b0df48681f59437f53d9d) | 从补丁后源码提取函数，用主机 UBSan 验证边界和记账路径 |

[联合结果和复现步骤](sm8650/sched-probe.md)覆盖 49 个厂商源文件和 3 个 ACK 临时编译单元。23 条跨候选引用找到位码导出，严格检查仍有 5 条引用缺少 4 个 GKI 符号。21 个单元测试和主机用例通过。既有 24 个模块的 995 条导入 CRC、11 处选定的 kCFI 调用及归档哈希复核通过。未重编内核，未放宽 KMI，未使用子代理，未操作设备。下一步核查 UFS 主机及一加存储扩展并汇总 KMI 缺口。

## 2027-01-01 · 一加 12 存储扩展候选

| 提交 | 改动和审阅重点 |
|---|---|
| [994f3b9a2](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/994f3b9a232b117cab63b6987b973878729daf9f) | 保留原厂 selector 1、1500 毫秒超时和三次尝试，复用 ACK 管理命令和恢复逻辑 |
| [64ba8767c](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/64ba8767cfe08de4ac2426f1bcbdd7556924bada) | 核对四个 UFS 扩展及 Write Booster 回退、自动休眠、运行时电源和两处 kCFI 调用 |
| [fb13f109c](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/fb13f109cadbb6cb21a9b725b18576b97373a756) | 主机模拟覆盖查询、超时、嵌套禁用和触发失败回滚 |

[存储扩展记录](sm8650/ufs-probe.md)含复现命令和待审阅路径。97 个外部引用中 96 个能在当前 symvers 中找到，严格检查拒绝缺失的 ufshcd_query_flag_ext。27 个单元测试和主机 UBSan 用例通过。没有改变 GKI、KMI 清单或已有的 24 个模块。未使用子代理，未操作设备。下一步处理主机回调、MSI 生命周期和 ICE。

## 2027-01-01 · UFS 厂商回调

- [70db8d159](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/70db8d1590a547dc9b85e79d10f548fb6e0418f9) 按请求区分厂商读取，同步 LRB 与 UPIU 的 LUN，按控制器注册和撤回回调，在 ACK 解析完成状态后处理 CCD。
- [ed4bbd32e](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/ed4bbd32e6ed989d3037331b61cc71a969c007b3) 用主机模拟覆盖跨控制器隔离、错误清理、返回长度和三处注册失败回滚。

[回调验证](sm8650/ufs-probe.md#控制器回调和请求身份)通过，三个现有 vmlinux 调用点与候选位码 kCFI 一致。110/111 个外部引用匹配，严格检查仍缺查询接口。27 个单元测试、两个 UFS 主机程序和已有 24 个模块的回归检查通过。无新增正式构建，未使用子代理，未操作设备。下一步审查 ESI 的 MSI 分配和回收、CPU 上线与 IPC 日志提供者。

## 2027-01-01 · UFS ESI、IPC 及 minidump

| 提交 | 改动和审阅重点 |
|---|---|
| [3cfc05c34](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/3cfc05c346847d42f8bf116c9ec3720570d008a7) | 独立编译 ESI 中断路径和高通 IPC 日志，按控制器保存 IRQ 和亲和性，避免重复增加休眠时间 |
| [bb304403c](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/bb304403c662c0433e02e21fa9165f5c79e06f6e) | 模拟 MSI、向量、IRQ 和 CPU 热插拔回滚，检查申请和释放的标识一致 |
| [8d0f428e2](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/8d0f428e2d7ee3e35e2cf3f884443c6ed219a84e) | 跟踪到 SMEM minidump，复用 WALT 空间检查，适配 DMA 迭代并验证引用回收 |

[联合验证和接口清单](sm8650/ufs-probe.md#esi-中断及日志链路)记录四个扩展对象、独立 ESI 代码与七个诊断源文件的结果。IPC 的 47 条导入均找到位码或现有符号提供者。综合已核查的 Gunyah、调度与 UFS，实际 GKI 缺少七个不同导出，其中四个已见于 System.map，三个只在隔离候选中实现。

本批复跑 27 个 Python 测试、三个 UFS 模拟程序和 DMA 迭代主机测试。严格检查按预期拒绝缺失导出。累计仍为一次内核全编、五次模块增量、24 个未签名模块。未使用子代理，未操作设备。下一步继续主控制器的 MCQ 资源、SCSI ioctl、ICE 和启动依赖，待真实 DDK 目标具备条件后再做增量。

## 2027-01-01 · 一加 12 完整 UFS 主控预检

[02c189489](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/02c1894897e8c57444a524175aa08ca51bd74e33) 在临时副本适配 MCQ、AHIT、SCSI ioctl、ICE、QTI、HWKM 和 TME。详见[主控结果、复现命令和未验证范围](sm8650/ufs-probe.md#完整主控和硬件加密)。原厂选中的六个主控对象通过 LLVM 联合链接，291 个外部引用中 286 个找到提供方。四组硬件加密相关候选的 73 条导入全部匹配。五个直接缺口包括两个核心接口及三个厂商符号。全局去重后为八个待处理 GKI 导出。

32 个 Python 测试、六个存储和诊断模拟程序、12 处实际 vmlinux 调用点对照通过。严格模式按预期返回 1。已有 24 个未签名模块的 995 条导入、117 条交叉引用、309 个导出及原有回调回归通过。一次内核全编、五次增量的计数保持不变。未使用子代理，未操作设备。尚未生成 ufs_qcom.ko 或可刷镜像。下一步验证高通时钟和一加设备信息提供方，继续查互连与 IOMMU 依赖。

## 2027-01-01 · 板级、供电、互连与 UFS 硬件加密

[5b29d98c5](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/5b29d98c59288a19a937cd31988ccbab5b5fe941) 增加 16 个实际 DDK 目标。[构建记录和复现方法](sm8650/storage.md)列出 build07 因私有头失败的目标、build08 修复及正式源码路径复查。累计一次 GKI 全编、七次模块增量请求。40 个未签名模块核对 1,386 条导入 CRC、139 条跨模块引用、394 个导出和 25 处选定的 kCFI 调用，隔离 depmod 无诊断。42 个单元测试通过。归档核验 117 个文件和原内核两个二进制。

完整 UFS 主控仍为位码，289/291 条导入找到来源。严格模式拒绝两个缺失的 UFS 核心接口和 minidump 间接依赖。已调查子系统仍缺八个不同的 GKI 导出。未修改 KMI 或重编内核，未使用子代理，未操作手机。下一步查一加设备树覆盖关系、SMMU、fastmap 地址池和 MSI 保留区。

## 2027-01-01 · 一加 12 IOMMU 与 SMMUv2

[dfc64ec3b](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/dfc64ec3b6eae48f280e7ac14708ff4bd7860048) 保留原厂 UFS 的 fastmap 地址池和 MSI 预留，接入四个模块。[适配说明和复现方法](sm8650/iommu.md)记录 6 个 waffle 入口、31 个设备树文件、12 个源文件和主机边界测试。build09 一次增量通过。累计一次 GKI 全编、八次模块增量请求。44 个未签名模块、1,717 条导入 CRC、153 条交叉引用、423 个导出、29 处选定的 kCFI 调用和 51 个单元测试通过。隔离 depmod 无诊断。原 40 个模块逐一比对一致，本批归档的 122 个文件及相邻内核二进制校验通过。

仍在 M1。八个待处理内核导出保持不变。未改 ACK、KMI 清单和启动参数，未操作设备或使用子代理。实装覆盖文件、DMA、可信加载、开机和加密存储均未验证。下一步继续核对时钟、完整互连与 IPC 日志、minidump 和 WALT 的依赖，合并确需内核侧修改的部分后再安排构建。

## 2027-01-01 · 诊断、RPMh、互连和时钟

| 提交 | 实际范围 |
|---|---|
| [f36a9cd0b](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/f36a9cd0b6da6fe728dc90b0e9478c76897a7772) | WALT 初始化后发布任务时间戳，minidump 使用原始 ACK 任务头，补入内核任务栈诊断 |
| [f8a613341](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/f8a6133418b33eeb77c9a999df9ec91cc279b7cd) | 新增 18 个 DDK 目标和实际模块验证 |
| [a8ccc3951](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/a8ccc39510e820985f68c6e539e0cda2a8ea8c43) | UFS 主控单独对照已产出的内核和模块符号，复核调用原型 |
| [c91c3e5c1](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/c91c3e5c12cf68f9e08bb860418ca287e5042a2c) | 临时复核严格 KMI 清单及两个跟踪点的配对要求 |

[完整结果与复现](sm8650/fabric.md)记录 build10 一次增量通过，累计一次 GKI 全编、九次模块增量请求。62 个未签名模块、2,501 条导入 CRC、273 条跨模块引用、641 个导出、52 处实际 kCFI 间接调用和 58 个单元测试通过。隔离 depmod 无诊断。原 44 个模块与内核三份产物不变。正式路径重新分析执行 0 个动作。归档的 167 个文件和相邻的两个内核二进制均校验通过。

仍在 M1。仅使用已构建提供方时，UFS 主控的 288/291 条导入能解析。sched_set_boost 等待完整 WALT，另外两项是 UFS 核心接口。已检查范围有 8 个直接内核导出缺口，Kleaf 清单复核还需两个配对迭代器。临时清单验证不代表 ABI 已通过。未更改 ACK、正式 KMI 或启动参数，未操作设备或使用子代理。下一步汇总核心补丁与预期 ABI 差异，核查 WALT 任务空间和剩余早期依赖后再安排内核构建。

## 2027-01-01 · PJD110 国行实装、核心 ABI 与六个隔离候选

[d5bdb9ef2](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/d5bdb9ef248d646d79214498af9f0a8da30de2e0) 增加[隔离核心验证](sm8650/core-abi.md)。重放 20 个对象，复用 3002 个缓存对象和 112 个 GKI 模块。876 条既有裁剪前 CRC 不变。原 10113 项 STG 与 ACK 逐字节一致，扩展后严格比较返回 4，增加 7 个函数和 3 个变量，正式 ABI 仍待评审。waffle 候选按实测布局默认预留 464 字节，显式早期参数仍可覆盖。

[29b2eaa0f](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/29b2eaa0fbc847f92f3d4cae1aa0f8fb91137e94) 增加[国行复核](sm8650/pjd110.md)。在解包目录核对 9 个镜像。国行 636 个名称、存放位置、4 份清单序号、早期硬依赖与 270 项符号用户统计均与 EX01 对应，内核 release 不同。24 个匹配的设备树组合通过离线 UFS 核对。原厂 F2FS 和元数据加密要求保留 wrappedkey_v0。

| 核查项 | 本批结果 |
|---|---|
| [早期清单](sm8650/pjd110-early.tsv) | 143 项加 1 个 DFR 依赖。54 个 DDK 和 6 个隔离候选同名，84 项待核对。6.18 这部分还需要 icc-clk。软依赖新增 msm_performance，qcom_tlmm_vm_irqchip 待查。 |
| 实际候选 | sched-walt、一加 SA、EAS、Frame Boost、ufs_qcom、gunyah_qcom 均已生成未签名 Kbuild 模块。另一批 62 个 DDK 保持不变。 |
| 联合离线检查 | 68 个模块共 3430 条导入 CRC、323 条跨模块引用、838 项导出。1094 个不同内核引用和模块导出通过受保护符号检查。隔离 depmod 无诊断。既有 52 处及候选 18 处 kCFI 调用分别通过，71 个单元测试与调度、UFS 主机模拟通过。 |
| 归档 | 候选目录 37 个文件通过 SHA-256。原 167 个文件、相邻 Image 和 vmlinux 通过校验。未归档原厂二进制。 |

**仍在 M1。** 本批无新增 Kleaf 请求，累计一次 GKI 全编、九次模块增量。分步验证后完成一次隔离入口复跑，未动原 ACK、正式 ABI、启动参数或手机，未使用子代理。下一步按国行清单核对未完成的板级供电、PDC、SCMI 和调度依赖，收敛正式设备目标与 ABI 方案。实际 DT 索引、可信加载、硬件加密与启动均待实机验证，没有可刷镜像。

## 2027-01-01 · 一加 12 中断、CPUCP、调压器与 PMIC

[6b631b648](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/6b631b6487c8bcee6b7a8f28515a27320c3a2538) 增加 [20 个电源与中断模块](sm8650/power.md)。公共目标 pineapple_power 合计 80 个模块。waffle_power 单独加入一加 PON 与重启策略，合计 82 个。build11 初次增量通过，随后发现厂商协议申请 128 字节接收空间超过 ACK 默认 104 字节，I²C PMIC 缺少描述。build12 仅改变这两个模块，修复容量选择和警告。累计一次 GKI 全编、十一次模块增量。正式路径重新分析执行 0 个动作。

| 项目 | 结果 |
|---|---|
| 国行硬依赖 | [144 项](sm8650/pjd110-early.tsv)中 74 个 DDK 和 6 个隔离候选同名，64 项待核。另需 icc-clk。81 个文件的 LZ4 估算为 9213765 字节 |
| 实装对照 | 24 个组合核对 PDC、CPUCP、SCMI、IPCC、SPMI、PMIC 和投票路径。原厂 59 个导出名称保留，另有一个 SCMI 查找接口。19 个重启命令与原因码逐项吻合 |
| 原 GKI | 82 个未签名 DDK、3247 条导入 CRC、308 条跨模块引用、701 个导出和 81 处选定 kCFI 调用。原 62 个模块及内核三份产物哈希不变 |
| 隔离联合检查 | 复用 6 个候选文件与隔离核心，共 88 个模块、4176 条导入 CRC、358 条跨模块引用、898 个导出、1185 个不同内核导入，另有 18 处候选 kCFI 调用。两组 depmod 均无诊断 |
| 测试与归档 | 79 个 Python 测试和 SCMI 主机模拟通过。新归档 211 项、相邻内核和候选索引均通过 SHA-256 |

**仍在 M1。** 未修改正式 ACK、KMI 清单或启动参数，未使用子代理或操作手机。实际启动、签名信任、硬件密钥、供电和休眠均待验证。两个构建基底仍需统一，扩展 ABI 有 10 项新增待评审。下一步核对国行剩余的调度与调频、温控、看门狗和内存依赖，先区分其他板型的条件选项。

## 2027-01-01 · 一加 12 调度和调频候选

[b8b1604bc](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/b8b1604bc8ee1a24214c5b05ec215d91e6b6b1da) 新增 [12 个 CPU 相关候选](sm8650/waffle-scheduler.md)，联合验证扩展到 100 个模块。对照 Alioth 的延迟出队检查和组 boost，保留 ACK 6.18 的 EEVDF 和 sched_ext。适配 WALT、SA、Frame Boost、UAG 和高通 CPUFreq。

| 项目 | 本批结果 |
|---|---|
| [国行首阶段](sm8650/pjd110-early.tsv) | 74 个 DDK 和 18 个隔离候选同名，合计 92/144，约 63.9%，52 个名称待核。加上 icc-clk 的 93 个文件共 26430528 字节，LZ4 -1 为 13421565 字节 |
| 硬件对照 | 24 个合并树中的 8 个 CPU 均映射到 4 个 EPSS 窗口，按拓扑顺序为 0、3、1、2。UAG 软件限频与硬件压力分开。真实计数器、温度和功耗待测 |
| 候选验证 | 4979 条导入 CRC 匹配，457 条跨模块引用，945 个导出，1269 个不同内核引用。depmod 无诊断。81 + 18 + 12 处选定 kCFI 类型、42 条 CPU 依赖和新增模块的 34 个原厂导出名称核对通过 |
| 测试 | 86 个 Python 测试通过。新增主机模拟覆盖 12 个初始化失败点、任务选择、boost、压力和跨域调频。原调度、SCMI、UFS 模拟通过。新目录重建 Kbuild、87 个编译单元及本批修改文件比对一致 |
| 构建成本 | 首次独立 Kbuild 遇到 3 处栈帧超限，随后 3 次局部增量，最后一次只重编 UAG 的 3 个源文件。正式 GKI、82 个 DDK 和隔离核心符号基底不变。累计一次 GKI 全编、十一次 Kleaf 模块增量 |

**仍在 M1。** 十项新增核心接口仍待评审，两个基底待统一。下一步核对温控、看门狗、内存和软依赖 msm_performance，继续追踪一加 sched_ext 的两个旧接口。未修改原始分支、操作手机或制作刷机包。无真机加载、可信签名、启动或硬件加密验证。本批未使用子代理。

## 2027-01-01 · 一加 12 调度软依赖与性能事件

[6484fb4bf](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/6484fb4bf59dc35d32a5e9e76bf94012cd27bd28) 接入 [msm_performance](sm8650/waffle-performance.md)，核对 2 个国行导出、WALT、PMU 和 SCMI 依赖。保留原厂三列统计。通过代理补齐固定 MSM 对象，先做 LLVM 预检，随后仅对这一个模块执行一次隔离 Kbuild。未增加正式 Kleaf 请求。空目录重新生成的构建选项与增量输入匹配。

- 82 个 DDK 与 19 个候选合计 101 个模块。5042 条导入 CRC 相符，其中 462 条跨模块。947 个导出和 1274 个不同内核引用通过保护检查，depmod 无诊断。另核 7 处 kCFI 类型，89 个 Python 测试、WALT 汇总与 PLH 主机模拟通过。
- 该模块属于软依赖，国行早期硬依赖仍有 92/144 同名。计入额外时钟和本次软依赖的 94 个文件共 26831800 字节，LZ4 -1 为 13651498 字节。超出 104 字节邮箱的请求会被拒绝，24 个设备树组合未见启用的 PLH 节点。
- **仍在 M1。** 继续核对 qcom_tlmm_vm_irqchip、温控、看门狗、内存和后续一加调度扩展。未使用子代理、连接手机或生成刷机包。正式 ABI、签名、加载、硬件加密、启动和稳定性均待验证。

## 2027-01-01 · 一加 12 CPU 暂停和热插拔

[42b21e50e](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/42b21e50e863ab47ffadb1694b8e23cf7ec664bd) 加入 [thermal_pause 和 cpu_hotplug](sm8650/waffle-cooling.md)。WALT 按生效请求的并集处理单核和整组重叠，热插拔仅恢复由本驱动下线的 CPU。24 组匹配树中 [39 条 CPU 温控映射](sm8650/pjd110-cooling.tsv) 相同。

- [普通启动硬依赖](sm8650/pjd110-early.tsv)有 74 个 DDK 和 20 个候选同名，合计 94/144，约 65.3%，50 个名称待核。加 icc-clk 和性能软依赖后共 96 项，LZ4 -1 估算 13929646 字节。
- 103 项联合检查通过。5120 条导入 CRC 相符，其中 464 条跨模块。950 个模块导出和 1279 个不同内核引用通过候选保护检查。depmod 无诊断。新增 14 处选定 kCFI 调用检查，94 个 Python 测试通过。主机按格雷码遍历 262144 种暂停组合，另测请求失败、CPU 上下线归属、注册和释放。
- LLVM 预检后仅请求一次两模块独立 Kbuild。空目录重新准备 21 项构建输入并与分步输入比较，前批 19 个候选和核心基底未变。正式 GKI 累计一次全编、十一次 Kleaf 模块增量。
- **仍在 M1。** qcom_tsens、bcl_pmic5 和 thermal_minidump 仍待适配，真实温控动作、CPUHP 并发和休眠待测。10 项扩展 ABI 待评审，两套基底待统一。未操作手机、生成刷机包或使用子代理。

## 2027-01-01 · 一加 12 温度传感器、限流与源码缺口

[1e673beab](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/1e673beabf332396ea9af86c005008d823e3110d) 接入 [qcom_tsens、bcl_pmic5 和 thermal_minidump](sm8650/waffle-sensors.md)。24 组匹配树均验证 44 个 TSENS 和 8 个 BCL 通道，另保留按 PMIC 能力创建的 vbat 温区。温度记录使用固定地址，提供方未就绪时在后续采样重试。BCL 按修订号区分读数和阈值比例。

- [国行早期硬依赖](sm8650/pjd110-early.tsv)同名 97/144，约 67.4%。[其余 47 项](sm8650/pjd110-pending.tsv)各核到一个代表性 C 文件。另查[18 项后续加载模块](sm8650/pjd110-source-review.md)。15 项网络和蜂窝功能仍缺对应版本的原厂源码证据，优先追踪 oplus_network_kernel_state_monitor。未确认需另取闭源文件。
- 82 个 DDK 和 24 个隔离候选联合验证通过。5285 条导入 CRC 匹配，含 477 条跨模块，953 个模块导出和 1299 个不同内核引用通过保护检查。depmod 无诊断。新增 21 处 kCFI 调用核对，99 个 Python 测试及主机模拟通过。计入额外时钟和性能软依赖共 99 个文件，LZ4 -1 估算 14718049 字节。
- 一次三模块独立 Kbuild，首次 BCL 缺模块描述。补充描述并隔离 BPM 采样后仅增量重编一个 BCL 对象，另两个模块哈希不变。空目录比对 24 项完整构建输入。正式 GKI 累计一次全编、十一次 Kleaf 模块增量。
- **仍在 M1。** 下一步核对看门狗、共享内存和二阶段温控提供方。十项扩展核心 ABI 仍待评审，两个基底待统一。未连接手机、制作刷机包或使用子代理。签名、真实温控、硬件密钥和启动均待验证。

## 2027-01-01 · 一加 12 实机基线与单 boot 交付约束

[dac13766c](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/dac13766c87226116c53d32c013216d3bc391bf5) 增加[设备只读核对和单 boot 检查](sm8650/pjd110-boot.md)。**只替换 boot，保留其余分区。** 已连接的 PJD110 运行国行 16.0.10.501(CN01) 的 6.1.141 内核，4 KiB，SELinux Enforcing。DTB 2 / DTBO 5。boot、vendor_boot、dtbo 和两个 DLKM 整分区哈希相符，init_boot 与原厂不同。未重启、写设备、改变设置或装卸模块。原始记录只在本地。

- [636 项原厂模块](sm8650/pjd110-boot.tsv)的 module_layout CRC 均与 6.18 不同。625 项常驻且 Build ID 匹配，包括全部 144 项早期硬依赖和 18 项源码待核模块。四域均使用 UAG。39 条 CPU 温控映射全部命中，实机另有一个同名 thermal-pause-1C 绑定。
- [179 个厂商请求](sm8650/pjd110-cross-stage.tsv)在 vendor 索引外还引用 51 个早期模块和两个系统模块，共 326 对关系、758 条导入。首项 msm_sysstats 依赖 qcom_dma_heaps。实机确认 oplus_network_kernel_state_monitor 已绑定，同版原厂网络源码仍有 15 项待定位。
- [54 个系统请求](sm8650/pjd110-system.tsv)对应 56 个 6.18 GKI 文件。3514 条 CRC 匹配，含 349 条跨模块引用。合并 106 个已有设备模块后共 162 项，depmod 无诊断，依赖集合保持不变。LZ4 -1 原始拼接压缩估算 17179528 字节。109 项 Python 测试通过。复用上批缓存，无新增编译或子代理。
- **仍在 M1，早期同名 97/144，约 67.4%。** 下一步按实际依赖核对 mem_buf_dev、oplus_bsp_mm_osvelte、qcom_dma_heaps、msm_sysstats 和看门狗。尚需解决二阶段单一版本目录可见性、rmnet 重载、两个构建基底统一、十项 ABI 扩展、可信签名和硬件加密。未制作刷机包，未验证 6.18 启动。
