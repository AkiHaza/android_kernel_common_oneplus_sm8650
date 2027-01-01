# Pineapple 的 Gunyah 和固件模块

[早期加载表](early.md)中 gh_arm_drv、gh_dbl、gh_msgq 在原厂的编号分别为 1、125 和 126。首批三个 DDK 目标组成 pineapple_gunyah_base。当前 pineapple_gunyah 聚合目标覆盖 14 个模块，共用一份设备配置和 4 KiB GKI。下方保留首批验证记录。

- [原厂 6.1 配置](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/arch/arm64/configs/vendor/pineapple_GKI.config#L39-L56) 选中 ARM64 支持、doorbell 和消息队列。对应的 [ARM64](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/arch/arm64/gunyah/modules.bzl) 和 [虚拟化驱动](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/virt/gunyah/modules.bzl) 构建声明都未要求前置模块。
- 依据 [Kleaf 集中配置](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/docs/ddk/config.md) 共用 ddk_config，保留 GKI 的 KMI 严格检查、CFI 和 MODVERSIONS。厂商头文件按依赖列出，优先使用 ACK 自带头文件。
- 消息队列的 gh_msgq_alloc_entry 只有同文件两处调用，没有声明或导出。[ACK 编译规则](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/scripts/Makefile.extrawarn#22) 的缺失原型检查与 CONFIG_WERROR 会拒绝这种外部定义。参照 [同平台修正](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L20445-L20453)，仅在集成目录生成加 static 的副本。原始源码不变。
- 合成的设备目录没有自己的 Git 仓库，首次写入模块信息时 Kleaf 无法取得 SCM 版本。按 [Kleaf 版本说明](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/docs/scmversion.md)，将校验后的 SoC 提交和时间戳写入该包的 workspace_status.json。模块版本附加 -op12 表示存在本地适配，ACK 仍使用自己的提交。

## 复现及增量编译

按[工作区说明](../../tools/sm8650/README.md)同步。需要 GNU patch、Git 和 Python 3，验证使用 Python 3.9 以上、kmod 和 binutils 的 readelf。以下在工作分支根目录执行。分析阶段只创建依赖图。实际编译一次请求全部目标，重复执行使用同一份缓存。应先确认宿主盘和内存余量。

```bash
set -euo pipefail
root="$HOME/OP12-6.18/ack618"
scripts="$PWD/tools/sm8650"
mkdir -p "$root/out"
python3 "$scripts/workspace.py" "$root" --manifest > "$root/out/sm8650.xml"
python3 -B "$scripts/ddk.py" "$root"
cd "$root"
kleaf=(tools/bazel --host_jvm_args=-Xmx1050m --host_jvm_args=-XX:ActiveProcessorCount=2)
flags=(--config=release --config=local --jobs=2 --make_jobs=2 --keep_going
       --repo_manifest="$root:$root/out/sm8650.xml" --extra_git_project=device/oneplus/sm8650)
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_gunyah)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
bin=$("${kleaf[@]}" info bazel-bin)
python3 -B "$scripts/verify_gunyah.py" "$root" "$bin"
python3 -B "$scripts/test_verify_gunyah.py" -v
```

校验仅覆盖离线可检查项。签名状态单列，正式交付前要核对设备信任链和模块策略。CRC 相符不能证明跨模块回调的 kCFI 类型一致，也无法证明真机可加载。禁止混装旧模块或直接使用这批产物启动。

## 2027-01-01 第一批离线验证结果

首轮两路并发构建的 4 KiB 内核和严格 KMI 符号列表检查通过。消息队列模块触发缺失原型错误，另有设备目录的 SCM 警告。次轮引入上面的单行修正和元数据，复用了同一个内核，两个顶层目标均通过。Bazel 用时 45.786 秒。Image、vmlinux、Module.symvers 的 SHA-256 和时间戳在两轮间一致。内核 release 为 `6.18.70-android17-6-g9a2b741e3933-4k`。

| 模块 | 对照同次 Module.symvers 的导入 CRC | 与源文件一致的导出 | 签名 |
|---|---:|---:|---|
| gh_arm_drv.ko | 10/10 | 5 | 无 |
| gh_dbl.ko | 19/19 | 10 | 无 |
| gh_msgq.ko | 24/24 | 8 | 无 |

三份模块均为 AArch64 可重定位文件，版本一致，未声明其他模块依赖，scmversion 为 `gd08fc445800a-op12`。[Kleaf 的生成器](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/impl/ddk/gen_makefiles.py#288) 写入 .modinfo 时去掉了前导连字符。脚本同时检查模块名、配置和导出冲突。

样本的 110 个早期待复核符号均未在这次 GKI 的 Module.symvers 中按原名命中。需要逐接口核对 6.18 重新编译后真实的导入。后续优先处理 gh_rm_drv 和调度依赖。此处未执行全量 ABI 差异报告、真机加载和启动测试。

## 2027-01-01 第二批离线验证结果

原始内核和 SoC 仓库保持干净。所有修改都在设备 DDK 包、工作分支的独立源码和逐文件补丁中。设备包使用 SoC 固定提交和 -op12 后缀。精确复现还需要工作分支的提交，因为仅凭 scmversion 无法区分补丁或还原 CPUSYS 来源。

### 接口和依据

- **固件**。从高通的 [SCM 对象列表](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/firmware/qcom/modules.bzl#L10-65) 取 SMC、legacy、SCM 后端、TZMEM 和 QTEE bridge。[一加配置](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/arch/arm64/configs/vendor/pineapple_GKI.config#L178-L216) 使用 MDT、SCM 和 secure_buffer 模块。ACK 的 [MDT](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/soc/qcom/Kconfig#61) 会选择 [SCM 和 TZMEM](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/firmware/qcom/Kconfig#9)。依据 [高通 6.12 配置](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/arch/arm64/configs/seraph.cfg#L218-219) 选择 SHMBRIDGE，需真机核对固件能力。只对所需头文件优先使用厂商声明。
- **编译差异**。SCM 的五个非导出辅助函数仅有同文件调用。移除重复的 arm-smccc 头文件路径，按 [同平台改动](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L2261-L2306) 限为 static。旧 [nth_page 定义](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/blob/ebdd1643cfdbf719fb59c6573ce0abe6e794a5cc/include/linux/mm.h#L227-L232) 在 SPARSEMEM_VMEMMAP 下就是页指针加偏移，按 [同平台 secure_buffer 改动](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L18293-L18310) 替换。校验脚本要求这一内存模型。trace 头文件改用模块内相对路径。
- **资源管理器**。高通 [私有声明](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/virt/gunyah/gh_rm_drv_private.h#L16-21) 已将 gh_rm_call 对应到 [ACK 的六参数 RPC](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/virt/gunyah/rsc_mgr.c#612)。成功且响应非空时由调用者释放响应。ACK 给辅助设备的 platform_data 传递 RM 指针。DDK 只引用该提交的 rsc_mgr.h，私有头需要随版本复查。保留 SCM 与 hyp 两路通知，未选用 legacy 或 AVF 替代路径。
- **引用计数**。[of_find_compatible_node](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/of/base.c#1074) 会释放传入的起始节点并返回新引用。查询时分别获取父节点引用，结果用 [__free(device_node)](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/of.h#138) 释放。移除成功分支重复的 of_node_put。
- **加载器和通知**。参照 [加载器与代理调度的作用域修正](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L20414-L20509) 和 [gh_rm_mem_append 声明](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L20556-L20567)，保留真实导出及代理调度对象。gh_irq_lend.h 使用双引号引用 gh_rm_drv.h。完整源码树的语法检查能找到旧头，DDK 沙箱只含声明的文件，首轮因此失败。仅为 gh_irq_lend 增加适配头所在目录后通过。
- **CPUSYS**。独立适配[一加 6.1 实现](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/soc/qcom/gh_cpusys_vm_mem_access.c)及同版本头文件。依据 [Pineapple DTS](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi#L2516-L2521)，peer-name 为 3，标签为 5，引用 hwfence_shbuf。只接受 CPUSYS 对端，其他机型须核对 DT。[HW fence 客户端](https://github.com/AkiHaza/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/qcom/opensource/mm-drivers/hw_fence/src/hw_fence_drv_utils.c#L468-L536) 在 READY 通知中查询共享状态。分配描述符后再变更所有权，保留权限和共享失败时的回滚，真实返回探测错误。remove 按 [ACK 回调类型](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/platform_device.h#241) 改为 void。RESET 只清除就绪状态，重启时的回收、重新分配、通知时序以及卸载仍需真机验证。

### 构建与离线验收

Bazel 首次增量构建用时 174.968 秒，13 个模块成功。单独修正 IRQ 头文件路径后重试用时 12.904 秒，168 次缓存命中，执行 4 个动作。两轮前后 Image、vmlinux、Module.symvers 的 SHA-256 和修改时间一致。累计一次内核全编和三次模块增量。GKI 和 DDK 均开启严格 CFI、MODVERSIONS、导出裁剪、模块签名保护和 SELinux 配置。

| 模块 | 导入 CRC | 其中跨模块 | 导出 |
|---|---:|---:|---:|
| gh_arm_drv | 10 | 0 | 5 |
| gh_dbl | 19 | 0 | 10 |
| gh_msgq | 24 | 0 | 8 |
| qcom-scm | 114 | 0 | 123 |
| secure_buffer | 41 | 1 | 5 |
| mdt_loader | 19 | 5 | 5 |
| gh_rm_drv | 87 | 8 | 78 |
| gunyah_loader | 180 | 33 | 3 |
| gh_cpusys_vm_mem_access | 22 | 6 | 1 |
| gh_ctrl | 18 | 0 | 1 |
| gh_rm_booster | 30 | 3 | 0 |
| gh_mem_notifier | 6 | 2 | 2 |
| gh_irq_lend | 21 | 15 | 10 |
| gh_panic_notifier | 60 | 16 | 2 |
| 合计 | 651 | 89 | 253 |

导入数包括每个模块的 module_layout，按模块累计。验证工具逐一检查 ELF、普通和扩展版本区段、导入和导出 CRC、导出来源、modinfo 依赖及无环性。另在隔离目录用 depmod -e -E 对照内核 Module.symvers，没有诊断。依赖顺序只表示硬依赖，尚未加入设备加载清单。EX01 首阶段样本的 144 个名称中命中 9 个，不能据此推定国行覆盖率。所有模块均未签名。

### 当前阻塞和需真机项目

- gunyah_qcom.ko 的两个平台钩子 gunyah_rm_register_platform_ops 和 gunyah_rm_unregister_platform_ops 在 [ACK 源码](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/virt/gunyah/gunyah_platform_hooks.c#84) 和 System.map 都存在。Clang 预检显示厂商对象需要它们，严格裁剪后的 Module.symvers 和 [QCOM KMI 清单](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/gki/aarch64/symbols/qcom#1271) 均未列出。该模块仍是启动缺口，未加入通过的目标。先合并其他子系统的实际需求，再评估最小的设备 KMI 清单变更。未关闭裁剪或放宽检查。
- 需真机核验 RM 探测、SCM 固件能力、CPUSYS 共享内存、HW fence 和虚拟机生命周期。可在原厂系统先用以下只读命令对照，日志可能受权限限制。未执行这些命令。后续只有在具备成套镜像和回退路径后才能验证新内核。

```sh
adb shell 'getprop ro.build.display.id; uname -r'
adb shell 'cat /proc/modules | grep -E "gh_|gunyah|qcom_scm|secure_buffer|mdt_loader|hw_fence"'
adb shell 'ls -l /sys/bus/auxiliary/devices/ /sys/bus/platform/drivers/gh_cpusys_vm_mem_access/'
adb shell 'dmesg | grep -iE "gunyah|gh_rm|cpusys|hw.fence|shmbridge|qcom.scm"'
```
