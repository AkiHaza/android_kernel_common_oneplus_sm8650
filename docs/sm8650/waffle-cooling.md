# 一加 12 的 CPU 暂停和热插拔

**M1 离线候选。** 在[性能事件](waffle-performance.md)的 101 项联合报告上加入 thermal_pause.ko 和 cpu_hotplug.ko。[国行早期清单](pjd110-early.tsv)第 110 和 112 项都有了同名候选。本批 144 个硬依赖中有 94 个同名，约 65.3%。尚未验证设备启动、温度读数或实际保护动作。

## 国行实装

[设备树检查](../../tools/sm8650/pjd110_cooling.py)在 8 份基础树与 12 份覆盖项中核对了 24 个匹配组合。每个组合的 [39 条温控映射](pjd110-cooling.tsv) 都相同。另在内存副本中分别更改中断、控制器状态、组掩码、别名、阈值、跨温区引用和通道，7 项异常均被拒绝。表中 sensor_id_or_minus_one 为 −1 时表示该引用不带通道参数。阈值及滞回保留原始整数。检查只读取 DT，没有设置新策略。

- 18 个暂停入口包括 8 个单核掩码、8 个 pause-cpuN 别名，以及两个分组。1C 选 CPU 2–4，E0 选 CPU 5–7。E0 跨越两个 CPUFreq 域。另有 8 个单核热插拔入口。8 个 pause-cpuN 没有 #cooling-cells 或 phandle，未发现指向它们的 DT 映射，用户空间实际使用情况待查。
- TSENS v2 有 3 个控制器，分别引用 15、16 和 13 个通道。15 个 CPU 温区对应 30 条被动保护映射。CPU 0–1 暂停与下线的原始阈值为 110000 和 112000，CPU 2–7 为 108000 和 110000。各自减去滞回后均为 100000。CPU 7 关联 3 个温区。这里只核对静态值，运行时固件、驱动和服务可能调整策略。
- 另有 9 条映射。pm8550vs_e_tz 同时请求两个组，xo-therm 请求 E0 和 CPU 3–7 的热插拔。socd 通过 bcl-soc 指向 CPU 4，原始值 100 不能按 CPU 温度换算。另核实 pm8550@1 和 pm8550b@7 两个 bcl-v5 控制器的中断与 8 个通道引用。

## 适配与验证

[两个驱动](../../tools/sm8650/waffle_cooling.py)以固定 soc-repo 的 thermal_pause.c、cpu_hotplug.c 及 thermal_pause.h 为对照，使用独立实现并[共用注册和退出逻辑](../../tools/sm8650/waffle-cooling.h)。每个模块持有自己的列表，同种控制器只支持一个实例。所有目标 CPU 首次同时在线后异步注册冷却设备。注册和执行失败有有限重试，最终失败写内核日志。退出时先移除 CPUHP 回调，撤销注册和排队任务，再释放生效的请求。同次模块驻留期间，释放失败会阻止直接重新绑定。

- [暂停](../../tools/sm8650/waffle-pause.c)保留原厂三个导出名及 WALT 的两个导入，沿用新版高通 GPL 导出属性。WALT 的 client_vote_mask 为每颗 CPU 的 PAUSE_THERMAL 只保留一个位。若 CPU 2 单核与 1C 同时生效，解除 1C 时只恢复 CPU 3、4。所有生效请求串行计算并集，按差集向 WALT 传递临时副本，成功后更新状态和通知。预先检查 WALT 保留的首个 32 位 EL0 CPU，避免在遍历组的途中才拒绝。真机 32 位能力掩码仍须确认。
- [热插拔](../../tools/sm8650/waffle-hotplug.c)通过不绑定单一 CPU 的工作队列调用 remove_cpu 和 add_cpu。ACK 的 device_offline 返回 1 表示原本已离线。驱动记录本次是否实际下线该 CPU，仅恢复由本驱动下线的 CPU。cur_state 返回已生效状态。工作排队成功不保证硬件已完成动作。持续失败、CPUHP 回滚、并发上线和休眠恢复仍须真机观察。
- 一加旧驱动在探测 thermal_pause 时注册 android_vh_disable_thermal_cooling_stats，把 disable 设为真。6.18 ACK 没有该钩子，所用 GKI 原始配置未启用 THERMAL_STATISTICS。本批未修改配置。构建前检查该差异、热管理、DT、CPU 热插拔和 WALT 选项。
- 原厂 thermal_pause 的 modules.dep 行包含 9 项，候选为 13 项。增加的传递依赖是 socinfo、minidump、smem 和 debug_symbol，直接模块依赖仍只有 sched-walt。cpu_hotplug 直接依赖内核。

| 检查 | 结果 |
|---|---|
| 构建 | LLVM 位码预检后一次独立 Kbuild 仅编译两个新模块。复用已链接的隔离核心、BTF、19 个候选和 82 个 DDK。空目录重新生成 21 项候选的构建清单，逐项对照分步输入。未重跑完整核心构建 |
| 联合检查 | 103 个模块，5120 条导入 CRC 匹配，含 464 条跨模块。950 个模块导出和 1279 个不同内核引用通过候选符号保护检查。依赖无环，depmod 无诊断 |
| 类型与测试 | 新核对 14 处 kCFI 调用，覆盖平台探测和移除、CPUHP、冷却注册和 sysfs。94 个 Python 测试通过，复核 82 个 DDK、选定回调类型及调度、性能和 SCMI 主机模拟。主机从候选源码提取实际函数，用替代的 WALT、CPU 和注册接口，以格雷码遍历 262144 种组合，另测参数被改写、下线归属、重试和退出。未覆盖所有操作顺序、真实锁竞争或硬件 |
| 局部载荷 | 94 个同名硬依赖加 icc-clk 共 95 个文件，26928544 字节，LZ4 -1 为 13701907 字节。计入 msm_performance 后 96 个文件，27329816 字节，LZ4 -1 为 13929646 字节。未计签名、CPIO、索引或启动内存 |

## 离线复现

按[工具说明](../../tools/sm8650/README.md)准备固定源码、Kleaf 产物和缓存，下载和拉取走已配置的代理。以下在 tools/sm8650 下执行，输出路径均使用新目录。已有 103 项报告时跳过 core_abi.py。完整入口会重放候选核心检查和全部候选构建。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B -m unittest discover -v
python3 -B check_cooling_cases.py
python3 -B check_performance_cases.py "$root" "$msm61"
python3 -Bu core_abi.py --waffle-cooling "$root" "$bin" "$msm61" "$vendor" "$houji" --report "$candidate"
python3 -Bu pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" --lz4 "$lz4" --report "$report"
git show f63552c11049b944d8aeb97d718f83e032c6fba6:docs/sm8650/pjd110-early.tsv | cmp - "$report/pjd110-early.tsv"
for name in dt cooling; do
  cmp "$report/pjd110-$name.tsv" "../../docs/sm8650/pjd110-$name.tsv"
done
```

**本批只验证冷却设备。** qcom_tsens、bcl_pmic5 和 thermal_minidump 的后续结果见[传感器与限流](waffle-sensors.md)。国行 qcom_tsens 与后续 qcom-spmi-adc5-gen3 都导入三项 thermal_minidump 接口。后续还需实测 minidump 提供方尚未就绪时的注册、移除和记录寿命。两个构建基底还需统一，10 项扩展核心接口仍待评审。无可信签名、真机加载、硬件加密或启动结论。
