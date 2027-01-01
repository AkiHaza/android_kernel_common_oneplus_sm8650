# 一加 12 中断、CPUCP 和板级供电

**PJD110_16.0.10.501(CN01) 仍在 M1。** [本批代码](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/6b631b6487c8bcee6b7a8f28515a27320c3a2538) 在 [62 个 DDK 模块](fabric.md)上增补 20 个。原 GKI 的 Image、vmlinux、Module.symvers 及已有 62 个模块全部保持不变。仅做主机与离线验证，未生成可刷镜像。

## 设备目标

[准备工具](../../tools/sm8650/power_ddk.py)使用固定的高通源码与 ACK 私有头，按 Git 对象校验一加 MSM 的五个文件。[适配补丁](../../tools/sm8650/patches/pineapple-power.patch)只作用于独立副本。[配置](../../tools/sm8650/ddk/Kconfig.power)继承 pineapple_fabric_config，20 项模块选择均来自 pineapple_GKI.config。ARM SCMI 核心、mailbox 传输、SPMI 总线、REGMAP_SPMI 和 REGMAP_I2C 已内建。

| 组 | 本批模块 | 离线核对项 |
|---|---|---|
| 中断和消息 | qcom-pdc、qcom_aoss、msm_qmp | PDC 接收 6.18 的 platform_device 参数，保留 SCM 读写、IPC 日志和 IPCC 路由 |
| CPUCP | qcom_cpucp、qcom_scmi_vendor、qcom_scmi_client | 协议 0x80、通道号、共享内存、协议登记和软依赖 |
| 性能与带宽 | qcom_llcc_pmu、qcom-pmu-lib、dcvs_fp、qcom-dcvs | PMU 计数映射、DDR 和 LLCC 快速投票、互连及原厂 bwprof_last_sample 参数 |
| 供电与 PMIC | rpmh-regulator、qti-regmap-debugfs、qcom-i2c-pmic、qcom-spmi-pmic、spmi-pmic-arb | 电压投票、代理消费者、PMIC 中断和寄存器访问。保持 QTI 调试接口的寄存器写入关闭 |
| 时钟和记录 | rtc-pm8xxx、nvmem_qcom-spmi-sdam、pmic-pon-log | RTC 窗口、两处 PON 日志 SDAM 及 NVMEM 注册 |
| waffle 选择 | qpnp-power-on、qcom-reboot-reason | 一加 6.1 的 PON 复位接口和 OEM 重启码，仅后者定义 OPLUS_OEM_BOOT_MODE |

[公共目标](../../tools/sm8650/ddk/BUILD.bazel) pineapple_power 合计 80 个模块。waffle_power 额外选择最后两项，合计 82 个。其余 SM8650 机型还要独立核对板型、协议、配置和 DT。qpnp-power-on 负责 PMIC 的复位路径，电源键事件另涉及 qcom-pon、pm8941-pwrkey 和一加通知模块。

## 源码和实装差异

- [24 个匹配组合](pjd110-dt.tsv)逐个检查可用节点及父节点状态。每组有 1 个启用的 SPMI 仲裁器，其 periph_irq 接到 PDC 输入 1，23 个 SPMI PMIC、3 个 I²C PMIC 和 14 个 SDAM。另有 61 个 VRM 和 11 个 ARC 调压器。未找到启用的 qcom,stub-regulator，原厂清单同名项仍保留待核实。未使用它代替实际电压投票。
- CPUCP 的 v1 节点没有 reg-names。按旧版顺序取 TX 0x17400000 长 0x10、RX 0x17d90000 长 0x2000。仅 v1 且没有名称时按序取资源，带名称或 v2 的路径仍按名称查找。IRQ 注册前将通道标为未绑定，待 mailbox 核心安装客户端后再发布。SCMI 使用通道 0，CPUCP 日志使用通道 1。
- ACK 的 drivers/firmware/arm_scmi/common.h 规定共享内存邮箱默认载荷上限 104 字节。国行 DT 没有 arm,max-msg-size 覆盖。厂商驱动固定申请 128 字节接收缓冲会触发 driver.c 的 xfer_get_init 大小检查。四种命令现在传入接收长度 0，由核心选择传输上限。发送端保留 16 字节协议头，PMU 映射为 8 × 9 字节，共 88 字节。超出调用者容量的回复返回错误并释放传输槽。[主机模拟](../../tools/sm8650/scmi_cases.c)覆盖四种命令、104 和 128 两种上限、超长、超时、释放与复用。
- 高通 SCMI 客户端保留多平台查找，纠正索引上界，归还 OF 节点引用，拒绝重复提供方，移除时清除对应指针。仍按固定总线常驻使用，热移除和固件厂商标识未实测。隔离 modprobe --show-depends 显示 CPUCP、厂商协议、客户端在 PMU 库之前出现。客户端同时被软依赖和硬依赖提及，模拟输出可能重复，不能抄作加载脚本。
- [国行核对](pjd110.md)通过 ELF 重定位逐项比对重启表，19 个命令、数值和顺序一致，末项 other 为 0x3e。重启原因指向 SDAM 0x7100 偏移 0x48 的第 1 位起共 7 位。未实际写入。20 个原厂模块的 59 个导出名称全部保留，另有 platform_get_qcom_scmi_device。未拿 6.1 的符号版本替代 6.18 的 CRC。

## 结果与限制

build11 用时 174.100 秒，执行 228 个动作，首次生成这 20 个模块。后续发现上述邮箱容量不匹配和 qcom-i2c-pmic 缺少描述的 modpost 警告。build12 用时 58.146 秒，执行 5 个动作，仅 qcom_scmi_vendor 和 qcom-i2c-pmic 两个模块哈希变化，警告已消失。切回正式源码路径后分析执行 0 个动作。累计一次 GKI 全编、十一次模块增量请求。

| 验证范围 | 实测结果 |
|---|---|
| 原 GKI 与 82 个未签名 DDK 模块 | 3247 条导入 CRC、308 条跨模块引用、701 个导出、81 处选定 kCFI 间接调用。隔离 depmod 无诊断 |
| 复用[六个隔离候选](core-abi.md)与候选核心符号表 | 88 项联合检查通过，4176 条导入 CRC、358 条跨模块引用、898 个导出、1185 个不同内核导入，另 18 处候选 kCFI 调用。隔离 depmod 无诊断 |
| [早期清单](pjd110-early.tsv) | 144 项中 74 个 DDK、6 个候选同名，64 项待核。硬依赖还需 icc-clk，共 81 个文件 |
| 测试与归档 | 79 个 Python 测试和 SCMI 主机模拟通过。新归档 211 个文件通过 SHA-256，另核对相邻 GKI 和候选索引 |

本次联合检查复用先前的隔离 ELF、保护清单与六个候选文件，未重编候选。两组的内核基底有别。扩展 ABI 仍有 10 项新增待评审。还需核查真实引导选择、模块签名与常驻、供电与中断初始化、休眠、温控、存储解密和启动。

## 复现

先按[上一批步骤](fabric.md)准备工作区和 62 个模块。保持下载和 Git 拉取走代理。MSM 部分克隆须已缓存 [BLOBS](../../tools/sm8650/power_ddk.py) 列出的五个对象。准备工具禁止隐式网络获取，遇到不同的既有副本会停止。以下使用相同的路径变量及构建数组。

```bash
export GIT_NO_LAZY_FETCH=1
cd "$scripts"
python3 -B power_ddk.py "$root" "$msm61"
python3 -B check_power_cases.py "$root"
cd "$root"
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:waffle_power)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
# 需要生成产物时执行
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
cd "$scripts"
python3 -B verify_gunyah.py --power "$root" "$bin"
python3 -B check_callbacks.py --power "$root" "$bin"
python3 -B -m unittest discover
```

需要从头生成扩展联合报告时使用下列命令。保留旧的 --modules 入口可重现 68 项报告。国行解析按报告中的精确模块集合选择输入，不会把其他目标的遗留文件混入。

```bash
python3 -B core_abi.py --power "$root" "$bin" "$msm61" "$vendor" "$houji" --report "$candidate"
python3 -B pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" --lz4 "$lz4" --report "$report"
git show 9ec35f10dd5bb84c41add493c2e078276ab98ad0:docs/sm8650/pjd110-early.tsv | cmp - "$report/pjd110-early.tsv"
cmp "$report/pjd110-dt.tsv" ../../docs/sm8650/pjd110-dt.tsv
```
