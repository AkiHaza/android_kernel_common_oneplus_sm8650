# 一加 12 四组调度候选联合验证

[隔离核心验证](core-abi.md)已在 waffle 副本预留 464 字节并生成完整调度模块。下文缺口对应未扩展的原 GKI。

[后续联合预检](fabric.md#时间戳与任务栈)加入三组诊断候选。WALT 新增一条对 minidump 注册函数的调用，导入变为 328 条，仍缺任务容量查询。下文保留原四组候选的数据。

2027-01-01，PJD110，ACK 6.18.70，4 KiB。**严格 KMI 检查未通过**。本轮在临时目录使用编译缓存中的 ARM64 参数，未改动实际 GKI、符号清单或启动参数，也没有生成这四个模块。

## 复现

沿用[首轮环境](walt-probe.md)及其固定版本。从工作分支的 tools/sm8650 运行以下命令。最后一条在当前 GKI 上预期报告 `DDK blocked by missing exports` 并返回非零。

```bash
python3 -B -m unittest -v test_sched_probe test_check_callbacks test_verify_gunyah
python3 -B check_sched_cases.py "$root" "$msm61" "$vendor" "$houji"
python3 -B sched_probe.py --require-kmi "$root" "$bin" "$msm61" "$vendor" "$houji"
```

[联合检查](../../tools/sm8650/sched_probe.py)还编译临时 ACK 副本中的 kernel/fork.c、kernel/sched/build_policy.c 和 kernel/sched/vendor_hooks.c。按模块合并位码定义，检查实际的导出标记，拒绝重名提供者和依赖环。现有 symvers 不含候选 ACK 导出。

| 候选 | 源文件 | 位码导出 | 外部引用 | 现有 symvers | 其他候选 | 缺失 |
|---|---:|---:|---:|---:|---:|---:|
| sched_walt | 26 | 24 | 327 | 313 | 13 | 1 |
| oplus_bsp_sched_assist | 14 | 84 | 155 | 152 | 0 | 3 |
| oplus_bsp_eas_opt | 3 | 19 | 35 | 30 | 4 | 1 |
| oplus_bsp_frame_boost | 6 | 68 | 88 | 82 | 6 | 0 |

23 条跨候选引用可按 Sched Assist、EAS、Frame Boost、WALT 的先后顺序解析。Sched Assist 和 EAS 均缺 `__tracepoint_android_rvh_place_entity`，Sched Assist 另缺 `sysctl_sched_latency` 及 `__tracepoint_android_vh_account_process_tick_gran`，WALT 缺 `android_task_vendor_data_size`。前两项在当前 System.map 中可见，后两项仅在候选补丁中提供。还需结合其他子系统的缺口审核导出范围。

## 行为和依据

- 原厂 [Kconfig](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/kernel/cpu/sched/Kconfig) 中 OPLUS_SCHED_GROUP_OPT 默认跟随 FAIR_GROUP_SCHED，OPLUS_FEATURE_SCHED_DDL 默认为 y。补齐配置片段省略的两项后，Sched Assist 比首轮多两个对象。
- [标志定义](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/sched.h#2484)中 ENQUEUE_INITIAL 和 ENQUEUE_WAKEUP_SYNC 共用 0x80。[同步唤醒](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/core.c#4440)还带 ENQUEUE_WAKEUP，[首次入队](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/core.c#5632)没有该位。[放置钩子](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/fair.c#5510)位于绝对 deadline 计算之后，候选同步移动 vruntime 和 deadline。仍需在 EEVDF 下验证延迟出队、相对截止期恢复、Swift 和抢占保护。
- [有效容量](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/fair.c#5228)已扣除硬件平均压力和频率压力的较大者。候选避免重复扣减，同时处理即时压力、内部限频和原厂倍率。EAS 写入倍率后要等下一次 WALT 刷新才发布给 Sched Assist，延迟未测。
- [计时补丁](../../tools/sm8650/patches/sched-tick-probe.patch)沿用原厂写回逻辑（见[旧调用点](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/kernel/sched/cputime.c#L500-L513)），让 IRQ 和普通分支均可接收 0 或 3 个 ticks。没有更改已有 android_vh_account_task_time 的签名。
- [任务空间补丁](../../tools/sm8650/patches/walt-storage-probe.patch)在[创建缓存时](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/fork.c#821)记录实际请求的额外字节数。task_struct 本体为 4736 字节，额外上限为 1280，默认为零。WALT 需要 464 字节，空间不足时在注册前返回 -ENOSPC。task_group 的预留区共 32 字节，WALT 使用前 12 字节，Sched Assist 指针在偏移 24。还需盘点其他共享者。

## 验证边界

21 个 Python 单元测试通过。[主机用例](../../tools/sm8650/sched_cases.c)从候选提取函数，开启 UBSan，覆盖 0 至 463 字节拒绝、464 字节注册、注册失败、频率及硬件压力、倍率解析、同步唤醒、截止期、延迟出队和 tick 记账。没有验证锁、并发、实际性能、DDK 链接、modpost、CRC 或模块加载。

接入前仍需解决 Sched Assist 和 Frame Boost 在注册永久钩子后退出的风险，核实两处 yield 回调、WALT 原厂附加对象的真实调用路径及 msm_performance 软依赖。**需真机**，按[任务布局检查](walt-probe.md#任务布局)核对启动参数和实际分配，再验证锁竞争、调度时延、帧率和功耗。
