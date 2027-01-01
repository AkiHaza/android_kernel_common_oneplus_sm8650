# 一加 12 的 SMMU 与 UFS fastmap

[实现提交](https://github.com/AkiHaza/android_kernel_common_oneplus_sm8650/commit/dfc64ec3b6eae48f280e7ac14708ff4bd7860048)在[原有 40 个模块](storage.md)之上增加四个 DDK 目标。固定 ACK 6.18.70，4 KiB，严格 KMI。上批的 40 个模块和内核三份主要产物均未改变。全部 44 个模块都未签名。CN01 实际板号、DTBO 选择、可信加载、启动和存储访问待验证。

## 原厂设备树

[设备树检查](../../tools/sm8650/iommu_topology.py)检查一加 modules 源码 `c951f93ec63f` 的 `kernel_platform/qcom/proprietary/devicetree`。22825 和 22877 两个项目各有 EVB、EVT1 和普通三个入口，六条双引号 include 链合计 31 个文件。入口都经过 qcom/pineapple-mtp-overlay.dts。qcom/pineapple.dtsi 中的 UFS 主控和 PHY 默认为 disabled，pineapple-mtp.dtsi 中均为 ok。检查范围仅含源码字面值与本地引用关系，未运行完整 DT 合并或解析实装 DTBO。

| 项目 | 一加源码中的值 |
|---|---|
| UFS 主控和 PHY | ufshc@1d84000，ufsphy_mem@1d80000，接口指向 ice_cfg |
| IOMMU | apps_smmu 指向 apps-smmu@15000000 对应 qcom,qsmmu-v500，SID 0x60，掩码 0 |
| TBU | anoc_1_qtb，SID 起点 0、数量 0x400，IOVA 宽度 36 位 |
| 客户端分配 | fastmap，dma-coherent，起点 0x1000，长度 0xfffff000，最后一个字节 0xffffffff |
| 中断 | gic_its 设备 ID 0x60，MSI 预留 0x1000 字节 |

## 适配与验证

一加 6.1 的 `drivers/iommu/qcom-iommu-util.c` 解析 qcom,iommu-dma-addr-pool 并保留可用区间的补集。固定高通 6.12 参考源改用 iommu-addresses，发现旧属性会返回 -EINVAL。[新补丁](../../tools/sm8650/patches/iommu-pineapple.patch)在有旧属性时解析原厂池，缺少旧属性时沿用新路径。[范围解析器](../../tools/sm8650/iommu-pool.h)检查 1 或 2 个地址与长度单元、长度、零大小、边界溢出和重叠。通用保留列表使用池外区间。fastmap 在初始化时独立标记两份位图中池外的页，再计入通用保留区和 MSI。对跨越或不相交的范围先裁剪，避免越界计算。

UFS 没有单独的 geometry 属性。按一加的页表规则，覆盖空间可以达到 4 GiB，实际 DMA 分配仍要排除首个 4 KiB。模拟中原厂的低地址窗口得到 0x1000 的 MSI 映射，下一笔普通 4 KiB 分配返回 0x2000。该结果以没有其他冲突的保留范围为前提。驱动继续使用 IOMMU 的地址翻译和 MSI cookie，保留默认未匹配流禁用旁路的策略。拒绝无效 MSI 大小、错误域类型或已有 cookie，失败时撤回分配。还要实测共享域、多个门铃地址、CPU 热插拔、域销毁以及休眠恢复。

适配脚本只从固定 houji 参考补丁取本组涉及的八个文件，再应用 Pineapple 差异。保留 QSMMUv500、4 KiB fastmap 和 LPAE。沿用 ACK 的每域页大小位图和页分配接口。高通 SMMU 及一加 KGSL 消费端用到 pgtbl_info，DDK 单独提供高通 adreno-smmu-priv.h。当前 GKI 未启用 DRM_MSM。后续 KGSL 也必须核对同一布局，尚未编译 GPU 驱动。QCOM_DMABUF_HEAPS=m 在本组仅用于原厂延迟映射接口的配置依赖，DMA-BUF 堆本体仍待接入。

| 模块 | ARM64 位码对象 | 位码导入 | 实际导入 CRC | 其中跨模块 | 实际导出 |
|---|---:|---:|---:|---:|---:|
| iommu-logger | 1 | 12 | 13 | 0 | 2 |
| msm_dma_iommu_mapping | 1 | 24 | 27 | 0 | 4 |
| qcom_iommu_util | 6 | 119 | 124 | 1 | 23 |
| arm_smmu | 4 | 162 | 167 | 13 | 0 |

[主机程序](../../tools/sm8650/iommu_cases.c)使用从补丁后源码抽取的函数和模拟的 DT、位图与 MSI 操作，用 UBSan 检查地址池、分组节点引用、回绕、区间空洞、分配失败、MSI 回滚以及失效后再分配。[单元测试](../../tools/sm8650/test_iommu_probe.py)还覆盖 SID 边界、重叠 TBU、错误的 parent、覆盖冲突与嵌套属性。实际 vmlinux 向模块的四处 kCFI 对照如下。

| 调用方 | 检查的目标 | 类型 |
|---|---|---|
| __traceiter_android_rvh_iommu_setup_dma_ops | __fast_smmu_setup_dma_ops | 0x0bcc59f8 |
| iommu_get_resv_regions | arm_smmu_get_resv_regions | 0x847563d4 |
| __iommu_paging_domain_alloc_flags 的第一处调用 | arm_smmu_domain_alloc_paging | 0x14425004 |
| iommu_domain_free | arm_smmu_domain_free | 0xc10d9428 |

## 复现

按[存储模块说明](storage.md)使用现有 4 KiB GKI 缓存、相同的固定源码、kleaf 数组和 flags。命令均使用绝对路径变量。仅同步时需要网络，下载及 Git 拉取走代理。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B "$scripts/iommu_probe.py" --cases "$root" "$bin" "$msm61" "$vendor" "$houji"
python3 -B "$scripts/iommu_ddk.py" "$root" "$bin" "$msm61" "$vendor" "$houji"
cd "$root"
targets=(//common:kernel_aarch64 //device/oneplus/sm8650:pineapple_iommu)
"${kleaf[@]}" build --nobuild "${flags[@]}" "${targets[@]}"
# 仅在需要生成模块时执行
"${kleaf[@]}" build "${flags[@]}" "${targets[@]}"
cd "$scripts"
python3 -B verify_gunyah.py --iommu "$root" "$bin"
python3 -B check_callbacks.py --iommu "$root" "$bin"
python3 -B -m unittest test_iommu_probe test_storage_providers test_ufs_host_probe test_ufs_probe test_sched_probe test_check_callbacks test_verify_gunyah
```

build09 一次通过，耗时 115.196 秒，命中缓存 478 次，执行 52 个动作。正式路径重新分析为 0 个动作。累计 44 个模块、1,717 条导入 CRC、153 条跨模块引用、423 个导出和 29 处选定的 kCFI 对照。隔离 depmod 无诊断，离线查询 arm_smmu 依赖得到 qcom-scm、qcom_iommu_util、iommu-logger 和 arm_smmu。37 个模块名与 EX01 参考清单的 144 个早期名称相同。未实际加载。主控、完整互连和时钟、调度及其余启动模块仍需继续适配。
