# 一加 12 存储依赖与板级模块

[后续诊断、时钟与互连构建](fabric.md)已把本批涉及的时钟和 IPC 提供方纳入实际模块检查。下文为 40 个模块阶段的历史记录。

本批以 PJD110 和 4 KiB ACK 6.18.70 为目标。[实现提交](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/5b29d98c59288a19a937cd31988ccbab5b5fe941)包含 DDK 目标、最小源码准备步骤、依赖和回调检查。沿用[早期 24 个目标](early-phy-sched.md)。未生成 UFS 主控模块、启动镜像或签名，未验证实机。

## 本批实际构建的 16 个模块

| 链路 | 新增模块 |
|---|---|
| 一加板级信息 | oplusboot、buildvariant、cdt_integrity、oplus_bsp_boot_projectinfo、device_info |
| 命令数据库、电源 | cmd-db、debug-regulator、proxy-consumer、gdsc-regulator |
| 互连基础 | icc-clk、qnoc-qos、icc-debug |
| 存储硬件加密 | tmecom-intf、hwkm、crypto-qti、ufshcd-crypto-qti |

第一次增量请求 build07 完成 15 个新增目标。ufshcd-crypto-qti 通过 ufstw.h 和 ufshid.h 引入私有 block/blk.h，在 DDK 沙箱中失败。去除两处未用引用，复查六个主控源文件和加密对象，按需拆分头文件集合。build08 完整通过，命中缓存 451 次，执行 28 个动作。正式提交后逐文件比对，重新准备 49 个源码和头文件，Kleaf 复查两个顶层目标，执行 0 个动作。Image、vmlinux、内核 Module.symvers 的 SHA-256 与初始 GKI 一致。

[板级适配](../../tools/sm8650/patches/storage-providers.patch)沿用 CONFIG_OPLUS_DEVICE_IFNO 和 SM8650、QCOM 标识。项目模块在真实产物中依赖 buildvariant、cdt_integrity、oplusboot 和 smem。设备信息使用 pde_data()，板级移除只撤回自有条目，复制原厂两个调用者的一次性 HPB 和 TW 状态。检查了 SMEM 长度、DDR 索引、注册回滚及调试回调。多控制器、重复探测和实际并发解绑仍需验证。

## 复现和验收

先按[早期构建](early-phy-sched.md)与[主控预检](ufs-probe.md)设置脚本目录、固定版本的 root、bin、msm61、vendor、houji 和 kleaf 数组。需要已有 pineapple_ufs_config 和 GKI 的缓存。准备阶段在设备集成包中创建按版本校验的文件，遇到不同内容时退出。所有网络同步通过代理，以下步骤使用本地源码。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B "$scripts/ddk.py" "$root"
python3 -B "$scripts/storage_ddk.py" "$root" "$bin" "$msm61" "$vendor" "$houji"
cd "$root"
flags=(--config=release --config=local "--repo_manifest=$root:$root/out/sm8650.xml"
       --extra_git_project=device/oneplus/sm8650 --jobs=2 --make_jobs=2 --keep_going)
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_storage)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
# 需要生成产物时才执行下一行
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
cd "$scripts"
python3 -B verify_gunyah.py --storage "$root" "$bin"
python3 -B check_callbacks.py --storage "$root" "$bin"
python3 -B -m unittest test_storage_providers test_ufs_host_probe test_ufs_probe test_sched_probe test_check_callbacks test_verify_gunyah
python3 -B check_ufs_cases.py "$root" "$msm61"
python3 -B ufs_host_probe.py --cases "$root" "$bin" "$msm61" "$vendor" "$houji"
python3 -B ufs_host_probe.py --cases --require-kmi "$root" "$bin" "$msm61" "$vendor" "$houji"
```

- 40 个未签名 ARM64 模块共 1,386 条导入 CRC，含 139 条跨模块引用，导出 394 个符号。25 处选定的间接调用类型匹配。42 个 Python 测试及主机模拟程序通过。
- 在单独的 lib/modules 目录用 depmod -e -E 对照真实内核符号表，40 条依赖记录，无诊断。modprobe --show-depends 离线核对加密、设备信息和 GDSC 顺序。未实际加载。EX01 早期 144 个名称中匹配 33 个，无法据此确定 CN01 的加载清单。
- 末条严格检查预期返回 1，只有最后一行与普通输出不同。仍缺 ufshcd_query_flag_ext、ufshcd_set_variant_ioctl，minidump 另缺 android_task_vendor_data_size。未修改 ACK 导出清单或放宽检查。

## 仅完成位码或拓扑检查的部分

[扩展提供方检查](../../tools/sm8650/storage_providers.py)覆盖 27 组、46 个源文件，包括本批已编译的 12 组非加密模块。847 条导入有 GKI、已构建模块或候选导出作为来源。统计得到 242 个位码导出。clk-qcom 使用 19 个源文件，选择 GDSC，排除 Krait。其余时钟、CRM、RPMh 和完整互连仍需解决 IPC 及 minidump 依赖。四个加密模块单独计数。

[拓扑检查](../../tools/sm8650/storage_topology.py)核对原厂 188 个互连节点的编号、连接方向及提供者。参考树缺少 MASTER_APSS_NOC，导致其 MASTER_UFS_MEM 为 52。一加原厂为 53。候选恢复原厂映射，保留原厂 GCC、TCSR 和 RPMh 时钟实现，核对主控与 PHY 各 9 个时钟引用。

| 从原厂绑定解析的路径 | 依次经过的节点编号 |
|---|---|
| UFS 到外部内存 | 53 → 557 → 9 → 560 → 28 → 561 → 4 → 512 |
| 应用处理器到 UFS 配置 | 3 → 559 → 15 → 571 → 35 → 553 |

主控 291 条导入中的 289 条找到来源。qcom_clk_set_flags 只对照了时钟候选，其 kCFI 为 0xc4a49ad1。register_device_proc 和 register_device_proc_for_ufsplus 对应 0xed2a4f34 和 0xfcf80144。主控与实际 GKI、正式模块的最终链接和全部回调仍待复查。还要验证实际的供电、时钟投票、IOMMU、MSI、固件响应、硬件包装密钥、复位恢复及加密存储读写。
