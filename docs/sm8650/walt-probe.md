# 一加 12 调度预检

[预检工具](../../tools/sm8650/walt_probe.py)只在临时目录里编译 LLVM 位码，没有把候选源码接入 Kleaf 或生成调度模块。以下结果独立于已编好的 [24 个模块](early-phy-sched.md)，其中 sched-penalty 仍缺两个软依赖。

## 复现

使用[平台准备步骤](platform.md)中的 root、bin、scripts、msm61、vendor，以及本地的 houji 检出。需要原先 4 KiB 内核的 `out/cache/last_build/common/init/.main.o.cmd` 和 pineapple_io_config。脚本要求原始源码 SHA 与受跟踪文件一致，并关闭 Git 按需获取。若另行准备源码，先确保代理已设置。

```bash
python3 -B "$scripts/walt_probe.py" --frame-boost "$root" "$bin" "$msm61" "$vendor" "$houji"
```

[Qualcomm 构建清单](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/kernel/sched/walt/modules.bzl)提供 24 个基本对象。[一加 Makefile](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/kernel/sched/walt/Makefile)另选 oem_sched/oem_fair.o 和 benchmark_test.o。两级 Git 符号链接依次指向 kernel/oplus_cpu 和 vendor/oplus/kernel/cpu，排除了 oplus_performance_5.10 同名副本。Frame Boost 使用同一来源的[六个对象](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/kernel/cpu/sched/frame_boost/Makefile)。

- 只提取[同平台参考](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch)里 18 份 WALT 源文件的差异，排除按 ksize 判断可用任务空间的代码。其 0005 补丁不涉及 WALT 源文件。未应用参考项目的全局编译选项或设备裁剪。
- [WALT 候选差异](../../tools/sm8650/patches/walt-probe.patch)沿用高通按 cgroup 和 cluster 选择迁移阈值的逻辑，保留一加原有的负载裁剪。benchmark 控制表改用按长度注册的 const 表，失败返回错误。两个额外对象只验证编译和导入。仍需连接真实调用点，验证 CPU7 离线、亲和性保存恢复和 cpuset 约束。
- [Frame Boost 候选差异](../../tools/sm8650/patches/frame-boost-probe.patch)参照 [ACK fair.c](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/fair.c#5099) 读取标量 util_est，任务值清除 UTIL_AVG_UNCHANGED，使用 arch_scale_cpu_capacity。按[调度事件](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/trace/events/sched.h#600)保留 runtime 参数。根据 [Binder 调用位置](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/android/binder.c#4004)从 current 获取恢复优先级的线程，计时器用 [hrtimer_setup](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/hrtimer.h)。还未解决 Frame Boost 的 sysctl、调试探针和永久钩子注册失败时的生命周期，不能直接加载。

## 2027-01-01 结果

沿用 GKI 的 ARM64 编译参数、CFI 和警告错误检查，追加原厂配置片段的 Oplus 开关，使用 8 CPU 的 WALT 默认配置。按模块分别用 llvm-nm 统计位码外部引用，排除模块内部定义和 Kbuild 生成的 __this_module。此处采用模拟的预处理选项，正式 DDK 的 Kconfig、链接优化、modpost 与 CRC 结果可能不同。

| 候选 | 源文件数 | 外部引用 | GKI、SMEM 或 socinfo 已提供 | 尚缺的源码提供方 |
|---|---:|---:|---:|---|
| sched-walt | 26 | 322 | 312 | Sched Assist 8 项，Frame Boost 2 项 |
| oplus_bsp_frame_boost | 6 | 88 | 82 | Sched Assist 3 项，EAS 3 项 |

工具逐个列出缺失项及其导出文件。找到源码中的导出语句无法证明导出已启用，也没有覆盖所有一加回调。完整链接前仍要重查模块间依赖环。

### 任务布局

[ACK 初始化](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/init/main.c#883)默认只分配 task_struct 本体，按 early parameter `android_arch_task_struct_size` 增加尾部空间。[访问函数](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/sched/task.h#232)对普通任务返回 p + 1，init_task 才使用独立垫区。当前预检的 task_struct 为 4736 字节，候选 walt_task_struct 需要额外 464 字节，配置上限为 1280 字节。walt_task_group 需要 12 字节，现有预留为 32 字节。

不能按 slab 舍入大小推断可用空间。最终对象布局、所有共享者、启动参数来源和实际分配均需核对。没有修改启动参数。**需真机**，等正式候选具备测试条件后只读核对 `adb shell cat /proc/cmdline` 和 `adb shell cat /proc/bootconfig`，并确认早期解析器确实接收参数。

### 下一批的具体阻塞

1. 原厂 Sched Assist 的 12 个选中对象中，初步语法筛查 4 个通过、8 个失败。涉及 schedule 和 sched_stat_runtime 回调、util_est、CPU 容量、min_vruntime、延迟出队及旧 cpufreq 接口。对照 [ACK 调度入口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/core.c#8046)核实参数。原厂的[计时处理器](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/kernel/cpu/sched/sched_assist/sa_common.c#L1828-L1843)通过 int 指针把 ticks 改成 0 或 3。[旧调用](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/kernel/sched/cputime.c#L500-L513)早于记账。[6.18 的现有接口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/cputime.c#494)没有这项写回能力，需另行设计并与其他 KMI 缺口一起评估。禁止通过强制转换回调解决。
2. 原厂 EAS 的 eas_opt 和 oplus_iowait 可单独生成位码，oplus_cap 仍受 CPU 容量存储和策略语义阻塞。[原厂 WALT](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/kernel/sched/walt/walt.c#L4523-L4541)更新 rq 的 cpu_capacity_orig，6.12 高通将它保存在 walt_rq 中。需统一处理热压、频率限制、原始值与倍率，避免两个回调覆盖同一次更新。
3. [6.18 的 place_entity](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/fair.c#5510)在绝对 deadline 计算后传入 flags。恢复相对截止期时可能提前返回。不能照搬旧版 initial 布尔含义或只调 vruntime。需验证 EEVDF 的延迟出队、唤醒与迁移，再决定接入方式。

后续见[四组调度候选联合验证](sched-probe.md)。上表保留首轮结果。补齐 Kconfig 默认值后应选 14 个 Sched Assist 对象。
