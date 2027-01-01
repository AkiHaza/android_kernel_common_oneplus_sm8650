# 一加 12 的 WALT、调度辅助与调频候选

**M1 离线结果。** [本批代码](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/b8b1604bc8ee1a24214c5b05ec215d91e6b6b1da)在 [6 个隔离候选](core-abi.md)上增加 12 个模块。与 [82 个 DDK](power.md)联合检查共 100 个。[国行首阶段](pjd110.md)的 144 个硬依赖中有 92 个同名，覆盖 63.9%。仍有 52 个名称待核对。两个构建基底尚未统一，没有制作可刷镜像。

## 选型和参考

- 目标为 PJD110 16.0.10.501(CN01)，4 KiB ACK 6.18.70，release 为 `6.18.70-android17-6-g9a2b741e3933-4k`。保留 ACK 的 EEVDF 和 sched_ext。只在 `--waffle-sched` 选项下加入一加 CPU 适配。其他 SM8650 机型需要分别核实 DT、温控和厂商接口。
- 经代理取得 [Alioth_Kernel](https://github.com/shore0227/Alioth_Kernel) 的 main 快照 `a5a0979d8c7a3279a93644a6dc4858eea3da82e7f4b83141604ec71baa4f0a42`。它是 Android 14 的 6.1.141 OKI。外层 README 提及一加 12，仅报告 Realme GT6 测试，内层 README 指向 Ace 3 Pro 基线。此仓库仅用于对照，不加入编译输入。
- 在 android14-6.1.141-oki 内对照 kernel/sched/fair.c 的 8670、8723、8741 行及 kernel/sched/core.c 的 11640、11863 行。前者检查延迟出队和入队状态，后者定义 schedtune.boost。kernel/oplus_cpu/sched/sched_tune/tune.c 提供按比例修正利用率的参考。该快照的 kernel/oplus_cpu/uad 与本地固定一加模块树对应目录逐文件相同。
- [准备工具](../../tools/sm8650/waffle_sched.py)根据一加 Makefile 和 pineapple_GKI.config 选出 29 个一加 CPU 翻译单元。高通 CPUFreq 来自固定 soc-repo，电源通知来自一加 MSM 6.1。合计新增 31 个，18 个候选共 87 个。三个补丁仅应用在临时副本。

| 新增模块 | 主要核对点 |
|---|---|
| oplus_bsp_task_cpustats、oplus_bsp_task_sched、oplus_bsp_schedinfo | 保持 ACK 记账钩子原型，从 SA 读取本 CPU 的 tick 数。复核任务运行时间和快切回调 |
| oplus_bsp_qos_sched、oplus_bsp_task_overload | 一加任务状态、QoS 和 WALT 负载均衡调用 |
| oplus_bsp_cpufreq_health、oplus_bsp_omrg、cpufreq_bouncing | 策略就绪、频率变化、联动通知与注销 |
| qcom-cpufreq-hw、oplus_power_notifier | EPSS、硬件周期计数和厂商通知 |
| cpufreq_uag、ua_cpu_ioctl | 频率上限、帧和触摸接口、EM 映射与策略切换 |

## 设备树与调度路径

[24 组基树和覆盖项](pjd110-dt.tsv)全部核对了 8 个 CPU 的 phandle、MPIDR、cluster、频率域和容量属性。EPSS 从 0x17d91000 起有 4 个 4096 字节窗口。下表的容量是设备树原始属性，运行时调度容量另由内核归一化。未合并的单份基础树不足以判断 PJD110 的频率域。

| CPU | cpu-map cluster | EPSS 窗口 | capacity-dmips-mhz |
|---|---:|---:|---:|
| 0–1 | 0 | 0 | 1024 |
| 2–4 | 1 | 3 | 1792 |
| 5–6 | 2 | 1 | 1792 |
| 7 | 3 | 2 | 1894 |

- [调度适配](../../tools/sm8650/patches/waffle-scheduler.patch)通过 WALT 的新版公平调度钩子调用一加 SA 的 UX、DDL 选择，传入 simple=false，由 ACK 完成实体切换。仅接受同一运行队列、实际排队的公平任务。任务及祖先均需入队、未延迟出队且未被 CFS 节流。空队列和 sched_ext 任务不参与替换。
- 组 boost 占 task_group 厂商字段的第 16–23 字节，WALT 使用前 12 字节，SA 组指针从第 24 字节开始。启用静态边界检查。读写范围为 −100 至 100，按当前任务所属组修正利用率。UAG 直接调用有类型的 sa_boost_util。没有复现所有原厂 QoS 覆盖策略，仍需结合实际 cgroup 文件和用户空间写入核对。
- SA 先装释放钩子再装复制钩子，然后补齐既有任务。分配缓存或安装初始钩子失败时向加载器报错。部分不可注销的钩子注册后若再失败，SA 或 Frame Boost 仍可能处于已加载状态，保留代码并通过只读 init_error 暴露错误。Frame Boost 检查 SA 状态，WALT 检查 Frame Boost 状态。其他消费者仍需逐个核实。帧组初始化失败时回收已分配组、sysctl、定时器和调试探针。
- [CPUFreq 适配](../../tools/sm8650/patches/waffle-cpufreq.patch)在没有 /soc/walt 的匹配树上为硬件计数路径提供 EPSS 接口，用无符号差计算 32 位回绕。实际计数器可读性、频率切换、离线 CPU、跨多次回绕和休眠恢复待测。OMRG 保留原厂快切后的通知方式，须核对实际约束效果。
- [UAG 适配](../../tools/sm8650/patches/waffle-governor.patch)按 CPU 掩码匹配能耗模型，在 RCU 内复制频率，按 CPUFreq 解析结果选择硬件索引。通过 RCU 发布和撤回每个策略的私有对象，退出前等待读者。IO wait 使用 BIT(12)，与 UCLAMP 分离。取 SMART、HIGH_PERF、PARTIAL_HALT 三个上限的较小值。软件压力单独存储，切换或解除限频时刷新容量。硬件、CPUFreq、历史和软件压力取最大值，解除软件限频不写硬件压力。

## 验证边界

| 检查 | 离线结果 |
|---|---|
| 构建 | 复用候选核心和 BTF。首次独立 Kbuild 报 3 个栈帧超限，4176、2192、4240 字节。改为有界堆缓冲。之后 3 次增量，最后一次只重编 UAG 的 3 个源文件。无新增 Kleaf 或 GKI 全编 |
| 补丁复现 | 在新目录重建 Kbuild，87 个源文件和 43 个本批变动文件逐字节匹配。原 GKI 的 Image、vmlinux、Module.symvers 和 82 个 DDK 不变。候选核心符号表和允许列表与第 13 批一致 |
| ELF 和依赖 | 100 项共 4979 条导入 CRC 匹配，457 条跨模块引用，945 个导出，1269 个不同内核引用通过候选符号保护检查。依赖无环，隔离 depmod 无诊断 |
| 选定调用 | 81 处 DDK、18 处原候选和 12 处新增 kCFI 类型核对通过。另查 42 条 CPU 依赖。12 个新增模块保留原厂 34 个导出名 |
| 主机模拟 | 86 项 Python 测试通过。新 UBSan 用例抽取实际函数，模拟 12 个初始化失败点、任务选择、组 boost、压力、频率上限、四域和稀疏硬件索引。既有调度、UFS 和 SCMI 模拟通过 |
| 国行载荷 | 92 个同名项和额外的 icc-clk 共 93 个模块，原始 26430528 字节，LZ4 -1 为 13421565 字节。未计 CPIO、索引、签名和加载内存 |

原厂 636 个模块中，旧 fmax_cap 和 uaggov_disabled 只见 UAG 引用，本批 UAG 已迁移接口。旧 register_walt_ops 和 register_hmbird_sched_ops 仍有 oplus_bsp_sched_ext 消费。get_targetload 与 test_task_is_hmbird 未发现直接消费者。ACK 已有 sched_ext 不能证明一加扩展兼容。

后续的[第 16 批](waffle-performance.md)已单独接入 msm_performance，仍保留本页的 100 项基线。新版源在当前配置下缺少原厂 cpucp_plh_init，原厂模块中未见它的直接导入，24 个组合也未发现启用的 qcom,scmi_plh 节点。旧驱动还会使用 QCOM SCMI 厂商协议，msm_kgsl 引用 msm_perf_events_update，须继续审查 PLH 协议和图形事件。qcom_tlmm_vm_irqchip 仍待核对。

**仍需正式 ABI 评审。** 10 项额外核心导出沿用隔离候选。未签名模块没有真机加载证据。需验证任务尾部、钩子注册、并发与锁、频率和温控、签名、SELinux、UFS 硬件密钥、开机与日用稳定性。不得用原厂 6.1 模块补齐。

## 复现

先完成 [waffle_power](power.md) 和 [候选核心](core-abi.md)所需的输入准备。MSM 稀疏仓库需要提前通过代理取到 include/misc/oplus_power_notifier.h 对象和 drivers/misc/oplus_power_notifier 源码。以下使用已有缓存和两个全新的报告目录，在 tools/sm8650 下执行。已有对应报告时可直接运行最后的固件检查。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B -m unittest discover -v
python3 -B check_waffle_sched_cases.py "$root" "$msm61" "$vendor" "$houji"
python3 -Bu core_abi.py --waffle-sched "$root" "$bin" "$msm61" "$vendor" "$houji" --report "$candidate"
python3 -Bu pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" --lz4 "$lz4" --report "$report"
git show a9a351718ff7eda6bb19489dc57bd4bcd67e6bed:docs/sm8650/pjd110-early.tsv | cmp - "$report/pjd110-early.tsv"
cmp "$report/pjd110-dt.tsv" ../../docs/sm8650/pjd110-dt.tsv
```

本轮实际复用了上次已链接的隔离核心，分步执行模块构建与检查。上述完整入口会另行重放核心与 ABI 检查。旧的 --modules 和 --power 分别保留 68 项和 88 项组合，不能用其报告比对本轮 100 项清单。
