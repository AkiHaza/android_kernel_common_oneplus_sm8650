# Pineapple 的 Gunyah 基础模块

[早期加载表](early.md)中 gh_arm_drv、gh_dbl、gh_msgq 在原厂的编号分别为 1、125 和 126。定义三个独立 DDK 目标和一个共享的配置，直接依赖 4 KiB GKI。聚合目标只用于请求这三份产物。资源管理器、虚拟机加载器和其他首阶段依赖仍待适配。

- [原厂 6.1 配置](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/arch/arm64/configs/vendor/pineapple_GKI.config#L39-L56) 选中 ARM64 支持、doorbell 和消息队列。对应的 [ARM64](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/arch/arm64/gunyah/modules.bzl) 和 [虚拟化驱动](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/virt/gunyah/modules.bzl) 构建声明都未要求前置模块。
- 依据 [Kleaf 集中配置](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/docs/ddk/config.md) 共用 ddk_config，保留 GKI 的 KMI 严格检查、CFI 和 MODVERSIONS。厂商头文件按依赖列出，优先使用 ACK 自带头文件。
- 消息队列的 gh_msgq_alloc_entry 只有同文件两处调用，没有声明或导出。[ACK 编译规则](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/scripts/Makefile.extrawarn#22) 的缺失原型检查与 CONFIG_WERROR 会拒绝这种外部定义。参照 [同平台修正](https://github.com/ninthcj/SM8650-houji/blob/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch#L20445-L20453)，仅在集成目录生成加 static 的副本。原始源码不变。
- 合成的设备目录没有自己的 Git 仓库，首次写入模块信息时 Kleaf 无法取得 SCM 版本。按 [Kleaf 版本说明](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/docs/scmversion.md)，将校验后的 SoC 提交和时间戳写入该包的 workspace_status.json。模块版本附加 -op12 表示存在本地适配，ACK 仍使用自己的提交。

## 复现及增量编译

按[工作区说明](../../tools/sm8650/README.md)同步。需要 GNU patch、Git 和 Python 3，验证使用 kmod。以下在工作分支根目录执行。分析阶段只创建依赖图。实际编译一次请求全部目标，重复执行使用同一份缓存。应先确认宿主盘和内存余量。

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
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_gunyah_base)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
bin=$("${kleaf[@]}" info bazel-bin)
python3 -B "$scripts/verify_gunyah.py" "$root" "$bin"
```

校验仅覆盖离线可检查项。签名状态单列，正式交付前要核对设备信任链和模块策略。CRC 相符不能证明跨模块回调的 kCFI 类型一致，也无法证明真机可加载。禁止混装旧模块或使用这三份产物单独启动。

## 2027-01-01 离线验证结果

首轮两路并发构建的 4 KiB 内核和严格 KMI 符号列表检查通过。消息队列模块触发缺失原型错误，另有设备目录的 SCM 警告。次轮引入上面的单行修正和元数据，复用了同一个内核，两个顶层目标均通过。Bazel 用时 45.786 秒。Image、vmlinux、Module.symvers 的 SHA-256 和时间戳在两轮间一致。内核 release 为 `6.18.70-android17-6-g9a2b741e3933-4k`。

| 模块 | 对照同次 Module.symvers 的导入 CRC | 与源文件一致的导出 | 签名 |
|---|---:|---:|---|
| gh_arm_drv.ko | 10/10 | 5 | 无 |
| gh_dbl.ko | 19/19 | 10 | 无 |
| gh_msgq.ko | 24/24 | 8 | 无 |

三份模块均为 AArch64 可重定位文件，版本一致，未声明其他模块依赖，scmversion 为 `gd08fc445800a-op12`。[Kleaf 的生成器](https://android.googlesource.com/kernel/build/+/bad99d6707af2ca1c4c444535e07d884bfcf6561/kleaf/impl/ddk/gen_makefiles.py#288) 写入 .modinfo 时去掉了前导连字符。脚本同时检查模块名、配置和导出冲突。

样本的 110 个早期待复核符号均未在这次 GKI 的 Module.symvers 中按原名命中。需要逐接口核对 6.18 重新编译后真实的导入。后续优先处理 gh_rm_drv 和调度依赖。此处未执行全量 ABI 差异报告、真机加载和启动测试。
