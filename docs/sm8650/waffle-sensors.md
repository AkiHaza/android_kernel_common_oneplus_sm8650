# 一加 12 温度传感器、电池限流和温度记录

**M1 离线验证，尚无可刷镜像。** 本批在 [CPU 温控](waffle-cooling.md) 的基础上补齐 qcom_tsens、bcl_pmic5 和 thermal_minidump 三个候选，对应[国行原始清单](pjd110-early.tsv)第 109、111 和 113 项。144 项普通启动硬依赖已有 97 个同名产物，约 67.4%。[其余 47 项和二阶段源码缺口](pjd110-source-review.md)单独核对。

## 设备与实现

[准备脚本](../../tools/sm8650/waffle_sensors.py)按 Git 对象取 13 个文件并应用[隔离补丁](../../tools/sm8650/patches/waffle-sensors.patch)。TSENS 和 BCL 的基础代码来自固定高通 SoC 树。热记录源码、头文件及 BCL 跟踪事件来自固定一加 MSM 6.1 树。trace.h 在副本中改用专属文件名，防止第二次包含时选中 WALT 头。原树和已构建提供方未改动。

- **TSENS**。24 组国行合并树均为 3 个 v2 控制器，各有 15、16、13 个通道。各控制器独立保存硬件特征、调试目录、IPC 日志和温度记录。修正初始化时重复释放设备引用，以及用于后续探测的初始化函数可能随 init 段释放的问题。读取实测值时等待 VALID，超时为 20 毫秒，阈值寄存器无需等待。返回码与带符号温度分开，避免将错误码或无效读数当作有效低温。保留 [39 条 CPU 温控映射](pjd110-cooling.tsv) 对照。设备资源逆序释放，IRQ 和温区先于日志及记录清理。
- **温度历史**。保留三项外部接口名，温区名称按 ACK 接口使用 const。名称与温度各 50 项，温度和计数偏移分别固定为 1000 和 1200 字节。等待 md_init_done 且提供方启用后才注册，未就绪时保留本地记录，在下次采样重试。记录失败不阻止正常测温。地址固定，更新时仅写原缓冲区。SMEM 移除会紧缩编号，因此不再调用按旧编号改地址的 msm_minidump_update_region。注销失败会记录错误并保留可能还在使用的内存，极端情况下会泄漏该缓冲区。需实机核查注销、重新绑定和转储解析。后续 qcom-spmi-adc5-gen3 仍要针对新接口重编验证。
- **电池限流**。两个 PMIC 节点均为 qcom,bcl-v5，带 qcom,pmic7-threshold。SID 1 和 7 分别引用通道 5–7 及 0、1、5–7。六个级别温区的触发值均为 1，SID 7 另有每区两个 100 的用户空间位置。两个电流阈值原始值为 10000、11500。沿用一加 6.1 的数字和模拟修订号判断，分开电流读数、阈值和 BPM 统计的比例。具体芯片修订仍须读取真机寄存器。
- **vbat 和跟踪**。一加 6.1 根据 ADC 能力直接创建 vbat，DT 的 8 个通道不能覆盖这个温区。候选按能力读取寄存器 0x48、0x49、0x4A，通过 thermal_zone_device_register_with_trips 创建三个只读被动阈值。ACK 保存探测时快照，旧接口按需读寄存器。若运行中固件改变门限，快照可能过期。bcl_stat 保留原字段，在设备树允许且事件启用时查询电池并归还引用。24 个组合均未见 bcl,support_track。BPM 采样与主保护读数分离。
- **中断和设备寿命**。BCL 先记录温区要求，再在 IRQF_NO_AUTOEN 申请成功后按需启用中断。冻结只暂停已申请的级别中断，在锁外等候线程退出，解冻和恢复按最新请求重新启用。注销时先撤销唤醒并等待中断释放，再释放温区和日志。设备 ID 可回收，notifier 回调在注册前赋值，失败沿 devres 回滚。未验证并发 IRQ、实际休眠、PMIC 和用户空间服务。

## 离线结果

| 项目 | 实际结果 |
|---|---|
| 构建 | LLVM 位码预检无缺失导入。一次独立 Kbuild 构建三个模块。首次 modpost 提示 BCL 缺模块描述，联合检查拒绝该产物。补充描述并隔离 BPM 采样后，增量只编译 qti_bcl_pmic5.o 并重链接 bcl_pmic5.ko，最终无告警。其余两个文件哈希不变。未新增正式 Kleaf 请求 |
| 联合检查 | 82 个 DDK 和 24 个隔离候选，共 106 项。5285 条导入 CRC 匹配，含 477 条跨模块引用。953 个导出和 1299 个不同内核引用通过候选符号保护检查。依赖无环，depmod 无诊断 |
| 接口 | 三个模块的直接提供方与国行同名。热记录依赖 minidump，TSENS 依赖热记录及 qcom_ipc_logging，BCL 依赖 qcom_ipc_logging。新增 21 处选定 kCFI 调用核对，涉及平台探测、温度、阈值、中断和资源释放 |
| 回归 | 99 项 Python 测试通过。重新核对 82 个 DDK、调度及性能模拟、SCMI、262144 种暂停组合。空目录重新生成 24 项完整构建输入，与分步构建时的 13 个传感器输入文件、编译选项及其他候选逐项核对 |
| 主机模拟 | [提取候选函数](../../tools/sm8650/check_sensor_cases.py)与[主机替代接口](../../tools/sm8650/sensor_cases.c)在 UBSan 下覆盖 4096 种 TSENS 编码、总线失败与超时、两种模拟修订各 65536 种 IBAT 编码、限流阈值、VBAT 边界、中断请求、唤醒失败、冻结和退出。温度历史测试包含 101 次采样、注册延迟、名称冲突、回绕和移除失败。未模拟真实总线时序与锁竞争 |
| 局部载荷 | 97 个同名硬依赖加 icc-clk 共 98 个文件，28406832 字节，LZ4 -1 为 14489680 字节。再加 msm_performance 共 99 个文件，28808104 字节，LZ4 -1 为 14718049 字节。未含签名、索引、CPIO 或启动内存 |

## 离线复现

按[工具说明](../../tools/sm8650/README.md)准备固定版本、缓存和预编译工具。在 tools/sm8650 目录执行。所需 MSM 对象要通过已配置的代理预先补齐。已有本批 106 项报告时，跳过 core_abi.py，以免再次构建。输出路径使用新目录。

```bash
export GIT_NO_LAZY_FETCH=1
python3 -B -m unittest discover -v
python3 -B check_sensor_cases.py "$root" "$msm61"
python3 -B check_cooling_cases.py
python3 -Bu core_abi.py --waffle-sensors "$root" "$bin" "$msm61" "$vendor" "$houji" --report "$candidate"
python3 -Bu pjd110_inventory.py "$root" "$bin" "$firmware" "$candidate" --lz4 "$lz4" --report "$report"
python3 -B pjd110_pending.py "$report/pjd110-early.tsv" "$root/soc-repo" "$msm61" "$vendor" > "$report/pjd110-pending.tsv"
for name in early dt cooling source-review pending; do
  cmp "$report/pjd110-$name.tsv" "../../docs/sm8650/pjd110-$name.tsv"
done
```

**下一步**优先核对看门狗、内存共享和二阶段温控提供方。正式 GKI 与隔离候选的基底仍需统一，10 项核心 ABI 扩展仍待评审。未签名候选不可直接用于设备。未验证启动、CPU 保护、电池限流、传感器实测、硬件密钥和日用稳定性。
