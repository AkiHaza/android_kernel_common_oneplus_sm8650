# 一加 12 国行源码缺口核查

**目前未确认有必须另行提供的闭源文件。** 国行 PJD110_16.0.10.501(CN01) 已有相关 6.1 二进制。若能获得这一版一加补充发布的 vendor/oplus/kernel/network/ 源码和构建声明，最值得先核对 oplus_network_kernel_state_monitor。无需重新下载完整 OTA。检查范围为内核模块，未判定所有原厂固件或 Android 用户空间服务是否可以从源码重建。

## 首阶段还缺哪些候选

[国行普通启动](pjd110-early.tsv)中，97/144 项有同名 6.18 产物。对[其余 47 项](pjd110-pending.tsv)，逐个核对了至少一个代表性 C 文件的 Git 路径和内容哈希。其中 soc 为 20 项高通 SoC 树、vendor 为 18 项一加驱动树、msm61 为 9 项旧一加 MSM 树。固定版本见[仓库清单](sources.md)。命中单个文件不保证所有条件编译源、头文件、专有接口或固件都齐全。cliffs、volcano 等板型的名字仍保留在原始清单内，尚无依据直接移除。

pinctrl_pineapple 还声明 pre 软依赖 qcom_tlmm_vm_irqchip。国行 ramdisk 没有同名文件或匹配别名。高通 SoC 和旧 MSM 都有 drivers/soc/qcom/qcom_tlmm_vm_irqchip.c，Git 对象分别为 ba6718db68d80ecfe6024ae4adbdd8ba5758ab6e 和 420217f18dbb0afde2e2225d979abd54293a9ba1。两份 Makefile 都依赖 CONFIG_QCOM_TLMM_VM_IRQCHIP。国行内核配置和旧 pineapple_GKI.config 均未见其赋值，24 个匹配组合未见启用的 qcom,tlmm-vm-irq 节点。仍需核查实际加载器如何处理该请求，不能据此认定已内建或直接删除依赖。

## 早期扫描未匹配的 18 项

[逐项清单](pjd110-source-review.tsv)沿用最初 EX01 表中 unresolved 的范围，再核对 636 个国行原厂模块。18 项均在 vendor_dlkm 的加载清单中，14 项也在恢复清单中，没有一项属于普通启动的 144 项硬依赖。未找到其他原厂模块直接导入这 18 项的导出符号。[实机采样](pjd110-boot.md)显示 18 项全部常驻，oplus_network_kernel_state_monitor 和 ubwcp 可见绑定。用户空间访问、动态查找、恢复模式依赖与功能仍需核查。

| 项目 | 可复查的出处与版本 | 国行证据与限制 |
|---|---|---|
| 15 项一加网络与蜂窝组件 | [一加网络目录](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/tree/c951f93ec63fbee49d468ee2f9d93ac0e807da67/vendor/oplus/kernel/network)的 105 个路径中未定位到这 15 个完整模块名。[社区 SM8845 参考树](https://github.com/Madara-Lab/Restore-SM8845-Modules/tree/623d43f441ae50b806e1c9d8802490d60c367920)有 15 个同名目录及相应 C 路径。该库说明部分内容由社区重建，目标为 Linux 6.12.58。本批只查目录、对象标识及说明，未引入其代码 | [一加 pineapple DT](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/c951f93ec63fbee49d468ee2f9d93ac0e807da67/kernel_platform/qcom/proprietary/devicetree/oplus/pineapple_overlay_common.dtsi#L105-L106)有 oplus,kernel_state_monitor 节点。国行 24/24 组合启用此节点。原厂模块依赖 qmi_helpers 和 qcom_ipc_logging，vendor 和恢复序号为 296 和 416。应优先取得对应一加源文件，核对 QMI 服务和用户空间接口 |
| ubwcp | [同平台 houji](https://github.com/ninthcj/SM8650-houji/tree/8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1/techpacks-mm/src/mm-sys-kernel/ubwcp) 的 ubwcp_main.c 和 ubwcp_hw.c | 19 个导出名与国行 ELF 相同。24/24 组合都启用主节点和两个上下文节点。原厂加载位置 439、585 均保留。版本、签名、调用约定、硬件行为未验证 |
| qbt_handler | [一加 SM8550 参考](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8550/blob/c462ef8ffab7a58e035ee04705b16cdfced494b1/drivers/soc/qcom/qbt_handler.c)，对象 5832179d12a94b15fe1202f5ae9fe1dd67b4052d | 原厂 ELF 与参考驱动均包含 qcom,qbt-handler，24/24 组合启用该节点。是否由本机指纹服务使用待确认 |
| nt36xxx-i2c | [一加 SM8475 参考](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8475/blob/7278ce9a3c8539b4630d6988cc80f90c31c07336/drivers/input/touchscreen/nt36xxx/nt36xxx.c)，对象 40e2a81bf7483606eed8218b84d85e94455f1bed | 国行 ELF 有 novatek,NVT-ts 和 panel_event_notifier 依赖，24 个组合未见该 compatible 启用。不能由此推断实际触控芯片 |

表中 enabled_merges 为匹配设备树组合数。0 仅适用于表中列出的 compatible，横线表示未据此判断。即使为 24，也只说明静态节点启用。不能直接推导探测成功、硬件实装或加载必要性。所有跨机型和社区来源都未作为本批实现使用。后续需要确认许可、版本与设备接口，原厂 6.1 模块不能直接装进 6.18。

## 离线复查

先按[国行检查](pjd110.md)生成报告，再在 tools/sm8650 执行。要求对应 Git 对象已缓存。若需补充，通过代理取得固定对象。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B pjd110_pending.py "$report/pjd110-early.tsv" "$root/soc-repo" "$msm61" "$vendor" > "$report/pjd110-pending.tsv"
for name in pending source-review; do
  cmp "$report/pjd110-$name.tsv" "../../docs/sm8650/pjd110-$name.tsv"
done
```

[盘点脚本](../../tools/sm8650/pjd110_sources.py)复核国行 ELF、DT 节点和 BCL 阈值。reference_scope 为此次查阅的参考来源，脚本不会在线搜索或获取外部代码。[待办清单脚本](../../tools/sm8650/pjd110_pending.py)读取原始构建声明对照和本地 Git 对象。复合目标只列代表性文件。
