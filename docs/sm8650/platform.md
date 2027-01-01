# 一加 12 的共享内存、中断和引脚控制

## 复现

从[工作区准备](../../tools/sm8650/README.md)和 [Gunyah 构建命令](gunyah.md#复现及增量编译)开始。执行到定义 flags 为止，然后执行下列命令。合并目标包含先前的 14 个模块，只需一次 build。msm61 和 vendor 分别指向一加 MSM `b2696d4a2bda` 和设备树 `c951f93ec63f` 的本地检出目录。

```bash
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_platform)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
bin=$("${kleaf[@]}" info bazel-bin)
python3 -B "$scripts/test_verify_gunyah.py" -v
python3 -B "$scripts/verify_gunyah.py" --platform "$root" "$bin"
python3 -B "$scripts/check_pineapple.py" "$root" "$msm61" "$vendor"
```

## 适配依据

- 高通 [soc 驱动](https://git.codelinaro.org/clo/la/kernel/qcom/-/tree/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/soc/qcom) 和 IPCC 的 void 回调改用 [ACK 的 remove 字段](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/platform_device.h)。硬件锁使用同一 ACK 的私有头。socinfo 补齐包类型声明，消除 557 的重复首项，按[一加旧表](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/soc/qcom/socinfo.c)为 557、577 返回 PINEAPPLE 和 PINEAPPLEP。
- 依据 [GPIO 接口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/gpio/driver.h) 与 [pinconf 定义](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/pinctrl/pinconf-generic.h)，set 返回 int，电平配置使用 PIN_CONFIG_LEVEL。休眠保存和恢复时仅在 GPIO 范围内检查线路有效性。恢复主机 EGPIO 功能索引 10，切换前验证功能存在。
- [一加基础 DTS](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi) 在 owner 节点直接列出 16 个 GPIO。高通新版驱动只遍历子节点。为旧布局沿用[原厂驱动](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/soc/qcom/gh_tlmm_vm_mem_access.c)的 GH_TRUSTED_VM、标签 0x8 及 READY 通知。分享与回收用锁串行化，释放时核对对端与句柄。保留子节点布局，拒绝两种布局混用。
- [DDK 规则](../../tools/sm8650/ddk/BUILD.bazel)让 pineapple_io_config 继承已有配置，新增七个选项仅用于本批驱动，避免反复配置固件和 Gunyah。变更集中于 [patches](../../tools/sm8650/patches)，不改固定上游树。

## 2027-01-01 离线结果

| 新模块 | CRC 导入数 | 其中跨模块 | 导出数 |
|---|---:|---:|---:|
| qcom_hwspinlock | 17 | 0 | 0 |
| smem | 26 | 0 | 8 |
| socinfo | 31 | 1 | 13 |
| qcom-ipcc | 32 | 0 | 0 |
| pinctrl-msm | 100 | 2 | 13 |
| pinctrl-pineapple | 7 | 3 | 0 |
| gh_tlmm_vm_mem_access | 38 | 12 | 0 |

build05 一次增量通过，用时 124.482 秒。Image、vmlinux 和 GKI Module.symvers 的 SHA-256 及时间戳均未变，原 14 个模块逐字节相同。21 个模块的 902 条导入全部匹配，其中 107 条跨模块。共验证 287 个导出。依赖图无环，隔离目录 depmod -e -E 无诊断。EX01 样本中 15 个早期名称命中。名称相同不能确认国行实装和加载顺序。

[源码检查](../../tools/sm8650/check_pineapple.py)比对[原厂引脚表](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/pinctrl/qcom/pinctrl-pineapple.c)等七张表。214 个引脚、211 个 GPIO、UFS_RESET 映射、16 个不重复且未保留的共享 GPIO 以及两个 SoC 名称均通过。手工注入 EGPIO 缺失、重复 GPIO、保留 GPIO、UFS_RESET 变化和错误的 557 首项时检查均失败。检查仅比较源码表和基础 DTS，未展开所有宏或板级 overlay。

## 需真机

完成可信加载和板级设备树核对后，按[计划](../SM8650-ACK-6.18.md#4-分阶段验收)采集只读证据。核对 socinfo、SMEM 硬件锁、IPCC 中断、TLMM 引脚所有权、屏幕休眠与唤醒、虚拟机重启后的共享和回收。尤其要验证 READY 重发、未收到释放通知和回收失败的行为。当前模块未签名，尚未验证 kCFI 回调、可信加载或开机。
