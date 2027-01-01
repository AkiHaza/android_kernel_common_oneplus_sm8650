# 一加 12 的 msm_performance 软依赖

**状态为 M1 隔离验证。** 在[一加 12 调度和调频](waffle-scheduler.md)的 100 项组合上，新增一个独立的 msm_performance.ko。它由 sched-penalty 在加载后请求，不占[国行普通启动的 144 个硬依赖](pjd110-early.tsv)。原有 92 个同名项、52 个待核对名称保持不变。qcom_tlmm_vm_irqchip 的提供方式仍需核查。

## 源码和接口选择

- 固定 soc-repo 的 drivers/soc/qcom/msm_performance.c 在 msm_perf_core_ctl_notify 中注释了核心统计的读取，且该配置未导出 cpucp_plh_init。直接使用它会丢失国行对应的 WALT 负载统计和部分厂商接口。
- [准备工具](../../tools/sm8650/waffle_performance.py)按 Git 对象校验一加 MSM 6.1 的源码和 include/soc/qcom/msm_performance.h，使用与 PJD110 一致的模块选项，在独立副本上应用[适配补丁](../../tools/sm8650/patches/waffle-performance.patch)。保留 cpucp_plh_init 和 msm_perf_events_update 两个原厂导出名。国行 msm_kgsl 引用后者，仍需另行验证图形调用端。
- 对照国行 ELF，三项直接依赖是 sched-walt、qcom-pmu-lib、qcom_scmi_client，另有 pre: qcom_scmi_client。检查 WALT 通知注册与注销、PMU 事件支持和读取、SCMI 设备查找五个实际导入。保留原厂每 25 个样本汇总及三列 sysfs 文本。WALT 有四域数据，此处只输出原接口的前三列，不能据此推断第四域的运行情况。
- 按 CPU 保存指令与周期计数，首次读取时检查 PMU 就绪情况，尚未就绪时可重试。热插拔通知通过工作队列发出。CPU 频率约束先解析整行，再更新请求。更新中途若底层报错，此前已生效的 CPU 请求可能保留。图形事件发布后才推进队头，读取按完整记录执行，队列满时让出最旧的一条。并发、功耗和用户空间兼容性待真机核实。

## SCMI 和测试

国行 24 个设备树组合未发现启用的 qcom,scmi_plh 节点。保留原驱动的匹配条件，未在 DT 中添加节点或假设固件主动支持 PLH。协议取得失败不发布句柄，设备释放时回收引用状态。滚动和启动分别使用 SPLH、LPLH 命令，保留 16 位字段并将奇数个字段用零补齐。厂商协议头占 16 字节，ACK 的 104 字节邮箱最多容纳 88 字节表数据。最大规格的滚动表和启动表分别占 180 和 100 字节，当前传输层会返回 -ERANGE。没有拆分或截断这些请求。

| 检查 | 结果 |
|---|---|
| 增量范围 | 先做 LLVM 预检，修正时间格式和缺失原型。只向独立 Kbuild 请求一次新增模块，复用前批核心、BTF、18 个候选和 82 个 DDK。另在空目录核对 19 项候选的构建清单和输入 |
| 联合结果 | 101 个模块，5042 条匹配的导入 CRC，其中 462 条跨模块。947 个导出和 1274 个不同的内核引用通过候选符号保护检查。隔离 depmod 无诊断 |
| 类型和主机模拟 | 新核对 7 处 kCFI 调用，涵盖平台探测、WALT 通知、SCMI 获取和放回及 3 处 PLH 调用。89 个 Python 测试通过。主机模拟覆盖两个统计窗口、表编码、补齐、启动与停止、传输失败和超限拒绝 |
| 国行局部集合 | 93 个硬依赖相关文件保持 26430528 字节，LZ4 -1 为 13421565 字节。加入软依赖后 94 个文件为 26831800 字节，LZ4 -1 为 13651498 字节。未计签名、索引、CPIO 和启动内存 |

## 离线复现

沿用[前批](waffle-scheduler.md)的输入和缓存，通过代理预先取得上述两个固定的 MSM 文件。在 tools/sm8650 下使用新的报告目录。只复查已有结果时可省略 core_abi.py。完整入口会从缓存重放核心并准备所有候选，本轮实际只增量构建新增模块。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B -m unittest discover -v
python3 -B check_power_cases.py "$root"
python3 -B check_performance_cases.py "$root" "$msm61"
python3 -Bu core_abi.py --waffle-perf "$root" "$bin" "$msm61" "$vendor" "$houji" --report "$candidate"
python3 -Bu pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" --lz4 "$lz4" --report "$report"
git show 252bed0cba4bebdaaa2ba88e5ac55863d5f8a2aa:docs/sm8650/pjd110-early.tsv | cmp - "$report/pjd110-early.tsv"
cmp "$report/pjd110-dt.tsv" ../../docs/sm8650/pjd110-dt.tsv
```

matched-with-performance.txt 只列出文件名。启动顺序、签名信任、SELinux、硬件密钥和实际加载均未验证。候选与原 GKI 仍有 10 项核心接口差异，未批准正式 ABI 变更，未生成可刷镜像。
