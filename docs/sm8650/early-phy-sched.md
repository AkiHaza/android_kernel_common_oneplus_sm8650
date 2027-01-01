# 一加 12 的 UFS PHY 与 sched-penalty

## 构建与离线核对

按 [Gunyah 构建命令](gunyah.md#复现及增量编译)设置 root、scripts、kleaf 和 flags，并运行 ddk.py。msm61 和 vendor 仍用[平台记录](platform.md)中的两个固定目录。下列命令合并构建 24 个目标模块。已有输出时可以只运行检查。外部模块需要相同 release、符号 CRC 和回调类型，签名及实际设备授权另行验证。

```bash
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_early)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
bin=$("${kleaf[@]}" info bazel-bin)
python3 -B "$scripts/verify_gunyah.py" --early "$root" "$bin"
python3 -B "$scripts/check_pineapple.py" --ufs "$root" "$msm61" "$vendor"
python3 -B "$scripts/check_callbacks.py" "$root" "$bin"
(cd "$scripts" && python3 -B -m unittest -v test_check_callbacks test_verify_gunyah)
```

## UFS PHY

- [一加 22825](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/oplus/waffle-22825-pineapple-overlay.dts) 和 [22877](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/oplus/waffle-22877-pineapple-overlay.dts) 引入同一份 [Pineapple MTP](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/qcom/pineapple-mtp.dtsi#L47-L97)。源码所示为双通道、PHY 的 reset index 0、主机的 TLMM 210 低有效复位和常开的内存 PHY GDSC。[国行镜像](pjd110.md)的产品号指向 22825。已离线合并所有匹配组合，真机索引仍待确认。
- [高通 6.12 源码](https://git.codelinaro.org/clo/la/kernel/qcom/-/tree/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/phy/qualcomm) 与[原厂标定](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/phy/qualcomm/phy-qcom-ufs-qmp-v4-pineapple.h)存在差异。恢复 RX0/1 的 RATE4 B0、B1、B4，HSG5 发送幅度及 S4 至 S7 四项预加重表项。头文件 SHA-256 为 `843a526cf3012a454267e2e169210326d47d2ba0bc20b4ce610ba9a594fff2a6`，逐字节与一加一致。[均衡策略与 Cliffs 别名](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/phy/qualcomm/phy-qcom-ufs-qmp-v4-pineapple.c)也按原厂保留。
- 按 [ACK generic PHY](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/phy/phy-core.c) 的提供者与消费者关系，先设置驱动数据和操作表再发布 PHY。校验 common_cfg 位于结构体开头。按 [OF 数组读取接口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/of.h) 用完整的三单元条目分配与读取可选调参数据。传递已声明的复位和供电资源获取错误，区分缺省资源。上电失败时反向释放本次启用的电源，保持原先的常开票。
- 仅构建通用 PHY 和 Pineapple QMP。其他板型的 Crow 及预硅 QRBTC 驱动另行核对。原厂 [UFS 主控制器](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/Makefile) 的 UFSFEATURE、UFSTW 和 UFSHID 等对象尚未接入。主机与 PHY 间的版本保存返回类型和均衡设置时序仍要联合验证。

## sched-penalty

[一加 6.1 实现](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/kernel/sched/walt/penalty.c) 单独成模块。保留两个任务槽、默认关闭、0 至 240 帧参数、目标进程筛选、帧余量，以及以下接口和权限。

- `/proc/sys/walt/sched_auto_penalty`
- `/sys/kernel/sched_penalty/parameters/{penalty_headroom,fps,target_pid}`

[ACK sysctl](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/sysctl.h) 按数组长度注册，使用 const 表和标准整数处理器。非法输入返回错误。以单调时钟计算跨 CPU 的时间差，释放锁后再睡眠，保留此前回调给出的 skip。相较旧代码，低于一微秒时保留正常 yield。

[调度入口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/syscalls.c#1389) 在获取 rq 锁前调用钩子。[受限钩子](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/trace/hooks/vendor_hooks.h) 没有注销接口。因此最后注册，失败回收 sysfs、kobject 和 sysctl，成功后模块保持驻留。保留 post 软依赖 sched-walt 和 msm_performance。这两者还未构建。高通 WALT 的 fixup.c 也注册同一钩子，将来必须测试两种注册顺序，避免重复睡眠。

## 2027-01-01 验证范围

| 新模块 | 导入 CRC | 其中跨模块 | 导出 |
|---|---:|---:|---:|
| phy-qcom-ufs | 45 | 0 | 22 |
| phy-qcom-ufs-qmp-v4-pineapple | 28 | 10 | 0 |
| sched-penalty | 20 | 0 | 0 |

build06 一次通过，用时 93.891 秒。Image、vmlinux 和 GKI Module.symvers 摘要和时间戳未变，原 21 个模块逐字节一致。24 个模块共 995 条导入，117 条跨模块，309 个导出。版本、依赖图和隔离 depmod 均通过。未签名，软依赖仍待满足。EX01 早期同名数为 18/144。

[二进制检查](../../tools/sm8650/check_callbacks.py)读取实际 vmlinux 和模块，在固定 ARM64 Clang r596125 的调用序列中提取类型值，与目标函数入口前的 32 位字比较。yield 的类型为 `0x41c8ce49`，另有 10 处通用 PHY 到 QMP 的间接调用相符。映射按源码指定，仅覆盖所列类型，不能证明运行时调用路径。依赖和回调解析单元测试共 14 项通过。临时副本中错改标定、均衡、别名、通道数、GPIO 和 GDSC 时六项检查均能拒绝。主机模拟时钟的 15 个 yield 事件通过，未覆盖并发、真实休眠或开机。

**需真机**。待可信加载、时钟、电源、存储主机与完整设备树具备后，按[计划](../SM8650-ACK-6.18.md#4-分阶段验收)核对模块、探测日志及实际 UFS 链路，记录双通道、Gear、错误计数、休眠恢复和调度参数。当前阶段没有可刷镜像。
