# 一加 12 首阶段模块来源对照

[逐项结果](cph2573-early.tsv) 对应 [CPH2573 EX01 对照样本](firmware.md) 的 144 个首阶段硬依赖。保留原表顺序。[国行 PJD110](pjd110.md) 的 144 个名称及原始位置已独立核实，最新构建状态见[国行清单](pjd110-early.tsv)。此表仅回答在指定版本中能找到什么声明，不能证明目标已启用、接口兼容、模块可以加载或可从设备删除。

| 数量 | 来源 | 证据 |
|---:|---|---|
| 81 | qcom-ddk | 高通 modules.bzl 的 registry.register 明确指定同名 out |
| 36 | oplus-ddk 或 oplus-kbuild | 一加本地模块定义或 obj-$(CONFIG_...)，其中两种都命中 2 项 |
| 10 | qcom-source | 旧输出目录中存在同名 C 文件或已确认的 qnoc-pineapple 源文件，未匹配同名注册项 |
| 17 | msm61-only | 前三类未匹配，按旧输出目录找到一加 6.1 Makefile。其他版本仍可能有等价实现 |

同名候选全部保留，每项以相对路径和行号记录。cfg 为声明引用的配置项，横线表示未提取。分析器用 Python AST 读固定版本的 Starlark 字面量，Kbuild 只识别直接赋值的首个对象，不执行文件，也不模拟条件、别名或运行时依赖。若新版本改为动态声明需重新核对。

## 先处理哪些差异

- [Gunyah ARM64](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/arch/arm64/gunyah/modules.bzl) 是样本首项。它与 doorbell、message queue 的注册项都没有前置模块依赖，适合先检查同一个 GKI 和共享 DDK 配置。
- 10 个源码候选包括 Pineapple 时钟 6 项、TLMM、UFS PHY、互连和 CRM。旧 [互连 Makefile](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/interconnect/qcom/Makefile#L35) 明确以 pineapple.o 组成 qnoc-pineapple.o。
- 17 项中有 8 项属于 Cliffs 或 Volcano。需核对项目号、DT 与运行时绑定。其余 9 项是调度 penalty、crypto-qti、TME、Gunyah CPU 子系统、Oplus 电源通知、开机按键、热管理 minidump、UFS 和互连测试。
- 原厂 [ufs_qcom](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/Makefile#L6-L11) 有 UFSFEATURE、UFSTW、UFSHID 条件对象。[新树的 ufs-qcom](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/ufs/host/modules.bzl#L24) 需要单独确认功能覆盖。仅归一化连字符会掩盖这个差异。

## 复现

在本仓库根目录运行。SOC 指向高通 d08fc445800a，VENDOR 指向一加模块 c951f93ec63f，MSM61 指向同版本一加下游 b2696d4a2bda。旧树可稀疏检出驱动相关目录。省略最后一个参数可独立检查新平台与厂商树，缺少旧树证据的条目会显示 review。

```sh
python3 tools/sm8650/early.py docs/sm8650/cph2573-modules.tsv \
  "$SOC" "$VENDOR" --msm61 "$MSM61" > /tmp/waffle-early.tsv
diff -u docs/sm8650/cph2573-early.tsv /tmp/waffle-early.tsv
```
