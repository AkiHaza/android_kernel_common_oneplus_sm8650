# PJD110 存储扩展预检

2027-01-01，ACK 6.18.70，4 KiB。当前只验证了原厂 UFS 主机内的四个扩展对象和一个临时核心编译单元。**实际内核仍缺一个导出**。没有生成 ufs_qcom.ko，没有接入设备或修改启动镜像。

## 复现步骤

沿用[平台预检](platform.md)的 root、bin、msm61 及 4 KiB 构建缓存。从工作分支 tools/sm8650 运行。最后一条在当前 GKI 上预期以非零状态结束。

```bash
python3 -B -m unittest -v test_ufs_probe test_sched_probe test_check_callbacks test_verify_gunyah
python3 -B check_ufs_cases.py "$root" "$msm61"
python3 -B ufs_probe.py "$root" "$bin" "$msm61"
python3 -B ufs_probe.py --require-kmi "$root" "$bin" "$msm61"
```

[工具](../../tools/sm8650/ufs_probe.py)核对 ACK 和原厂 SHA，禁用 Git 按需获取。原厂 [Makefile](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/Makefile) 选中六个对象。四个扩展使用实际 GKI 的 ARM64 参数，追加原厂配置和[默认开启的 UFSTW_RESTORE_WB](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/vendor/Kconfig#L36)。ufshcd.c 使用核心自己的缓存参数。所有改动限临时目录。正式 DDK 的配置、链接和裁剪结果需重新检查。

## 接口和行为

- [原厂 Turbo Write](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/vendor/ufstw.c#L118-L179) 对共享缓冲区使用 index 0，对独立逻辑单元沿用原索引。两者均使用 selector 1。[原厂标志查询](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/vendor/ufsfeature-mimic.c#L952-L1032) 每次等待 1500 毫秒，最多发送三次。[实际 ACK](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#3499) 的 flag 接口固定使用 0，属性查询只接受属性操作码。
- [核心候选](../../tools/sm8650/patches/ufs-query-probe.patch)增加 ufshcd_query_flag_ext，保留原入口的参数、selector 0 和 dev_cmd_timeout。[一加适配层](../../tools/sm8650/ufsfeature-mimic.c)传入厂商选择器、超时和同步 UPIU 事件回调。回调只在命令锁内观察发送、完成或失败，不能递归提交命令。命令组装、IID、[内嵌 completion、时钟读锁和超时竞争](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#3290)及 [MCQ 清理](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufs-mcq.c#584)均沿用本次固定的 ACK 代码。原厂 mimic 的私有 TM 和 BKOPS 实现没有选中调用者，脚本对这些调用做了检查。
- [扩展候选](../../tools/sm8650/patches/ufs-feature-probe.patch)使用[具名长度字段](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#2443)和 linux/unaligned.h。退出失败路径时保留 ioctl 复制错误和 HID 查询错误，并在恢复超时或状态无效时归还运行时电源引用。
- [暂停和恢复命令处理](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#1276)在当前内核中没有导出。脚本直接从固定源码提取四个函数，仅改为文件内名称和可见性。按[同一内核的调用方式](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufs-txeq.c#1434)选用一秒排空上限，失败直接退出。原厂无限等待且忽略结果，这项行为变化需验证。
- HID 采用 [ACK 的 AHIT 计数](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#4767)，暂停命令后增加禁用深度并写零，最后一位使用者释放时恢复当前设定值。保留手动禁用与操作期间的独立状态。原厂主机另有 broken_ahit_wa 路径，会在命令完成后直接写寄存器。还需协调该路径以及复位和恢复时的重编程。

## 结果和边界

| 项目 | 结果 |
|---|---|
| ARM64 LLVM 位码 | ufsfeature、ufsfeature-mimic、ufstw、ufshid 和临时 ufshcd.c 均通过 |
| 现有 Module.symvers | 合并四个扩展后的 97 个外部引用中有 96 个匹配名称，缺 ufshcd_query_flag_ext |
| 位码 kCFI | 扩展函数声明与定义均为 0x8e16e352，两处间接调用及回调均为 0x0c8ac1a4 |
| 严格检查 | 缺少导出，报告 DDK blocked by missing exports |
| 单元和主机用例 | 27 个 Python 测试通过。UBSan 主机模拟覆盖原入口、厂商查询、重试、事件顺序、暂停失败、运行时电源和触发回滚 |

[模拟用例](../../tools/sm8650/ufs_cases.c)使用从候选提取的函数以及受控的设备和主机操作。没有验证真实中断、队列排空、锁序、超时恢复、CRC、模块签名或硬件性能。设备是否使用 Samsung QLC 和这些选件仍需核实。**需真机**，待正式候选具备测试条件后用 `adb shell cat /proc/modules` 及 `adb shell dmesg | grep -iE 'ufshcd|ufs_qcom|ufstw|ufshid|mcq'` 只读核对加载和探测，确认固件、逻辑单元、休眠和错误恢复。

后续需适配主控制器和 ICE。主机头已去掉重复的 DME 和休眠时间定义、旧的 MSI 内部字段访问。接入主机时须同步改用作用域锁，避免在[核心处理](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#9021)前重复增加 100 微秒。还需复核命令准备时已填充的请求头、MCQ 完成状态来源和跟踪钩子生命周期。

## 控制器回调和请求身份

在第一轮命令的 `ufs_probe.py` 后增加 `--hooks` 以复现第二轮。主机用例自动包含两个测试程序。四个扩展对象新增回调后，111 个外部引用中有 110 个匹配现有 symvers，仍缺相同的查询导出。

- [原厂上下文命令](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/vendor/ufsfeature.c#L164-L209)以一个控制器共享的布尔值标记查询。[ACK 先组装 UPIU](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#2847)，[再通知准备回调](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#3126)。候选按[固定 scsi_lib.c](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/scsi/scsi_lib.c#297)申请并同步执行请求，保持队首提交、三次重试预算和 30 秒超时。用请求指针区分并发 I/O，检查 READ_10、命令长度、厂商标志和目标 LBA，更新 LRB 与已组装的 UPIU 里的 LUN。SCSI 非零结果返回错误，部分传输将未返回的尾部清零。
- [原厂完成回调](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/ufs-qcom.c#L1297-L1319)只看传输描述符。[ACK 按队列类型选择状态来源](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#869)，在[解析完成后](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#5854)才调用 transfer_rsp_status。新回调仅在成功回复、状态正常且长度符合 CCD 协议时写入感知数据。
- [候选回调](../../tools/sm8650/ufs-feature-hooks.h)按控制器注册，在原厂 Samsung QLC 条件命中并初始化后才启用。注册失败逆序撤回，退出时同步回调并取消三个工作项。注册位置移至可以传播错误的 variant init，其他存储配置也会经历注册步骤。需评估非 QLC 设备的影响以及复位、移除和其他回调的生命周期。
- [主机候选补丁](../../tools/sm8650/patches/ufs-hooks-probe.patch)应用于临时 ufs-qcom.c。对该文件只检查接线，编译的是扩展内的处理器。实际 vmlinux 的 prepare_command、transfer_rsp_status、update_sdev 三处间接调用与候选位码类型分别匹配 0xae872cf1、0x2388812c 和 0x2355142b。
- [控制器模拟](../../tools/sm8650/ufs_hook_cases.c)覆盖三个注册失败点、重复撤回、不同控制器、无关请求、写命令、两处 LUN 更新、错误和正常完成、映射失败与短读。模拟提供的是完成状态输入，未执行真实中断和设备 I/O。

## ESI 中断及日志链路

第三轮在 --hooks 基础上加入 ESI。沿用前述命令的参数，vendor 和 houji 与[调度联合预检](sched-probe.md)相同。以下两个预检去掉 `--require-kmi` 可复核已知缺口，保留该选项则均返回非零。第一条同时启用 --hooks。主机用例现在包括 ESI。

```bash
python3 -B ufs_probe.py --esi --require-kmi "$root" "$bin" "$msm61"
python3 -B minidump_probe.py --cases --require-kmi "$root" "$bin" "$msm61" "$vendor" "$houji"
python3 -B check_ufs_cases.py "$root" "$msm61"
```

### 中断生命周期

[原厂 ESI](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8650/blob/b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb/drivers/ufs/host/ufs-qcom.c#L6270-L6334)申请中断时用 desc，回滚却传 hba。CPU 上线回调还引用第一个控制器，亲和性提示指向栈上掩码。参考 [ACK 同类驱动](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/host/ufs-qcom.c#2262)，[ESI 候选](../../tools/sm8650/ufs-esi.h)为每个非轮询队列保留中断号、索引和主机。申请和逆序释放共用队列记录指针。监控与亲和性调整使用这些记录，无需访问 MSI 内部数据或遍历描述符。保留原厂 6.0.0 控制器的寄存器条件和 CQ 更新计数。

CPU 上线使用[多实例接口](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/cpuhotplug.h#343)定位具体主机，掩码随主机存活。热插拔注册失败时回收中断并返回错误，交给 [ACK 选择后续路径](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/ufs/core/ufshcd.c#9300)。退出时先取消监控、撤回热插拔，再释放中断及 MSI。主机补丁同步删除重复的 PA_HIBER8TIME 增量。仍需核实真机簇编号、MSI 映射、重置后重新使能、回调和挂起 I/O 的退出顺序。

[ESI 预检](../../tools/sm8650/ufs_esi_probe.py)仅将该部分主机代码、原厂日志宏及相关头文件独立编译，并按实际 variant ops 检查 config_esi 的类型。37 个导入中 36 个由当前 GKI 提供，ipc_log_string 由高通 IPC 位码导出。主机模拟覆盖轮询排除、分配失败、三处向量缺失、三处 IRQ 申请失败、热插拔失败、重复配置及回收。没有编译整个 ufs-qcom.c。

### IPC、SMEM minidump 和调度

[IPC 的模块清单](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/kernel/trace/modules.bzl)要求两个基本对象。Pineapple 选择 16 个 minidump 日志缓冲区，没有选字符设备。仅启用 --esi 时，IPC 的 msm_minidump_enabled 和 msm_minidump_add_region 无提供者。[扩展检查](../../tools/sm8650/minidump_probe.py)按[高通模块清单](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/soc/qcom/modules.bzl#L584)和[默认传输选项](https://git.codelinaro.org/clo/la/kernel/qcom/-/blob/d08fc445800a9ed9466ffed45620a3e69cb43e36/drivers/soc/qcom/Kconfig#L820)加入 debug_symbol 和 SMEM 版本的 minidump，并复用已构建的 smem 符号表与调度补丁后的头文件。

| 代码 | 文件 | 位码导出 | 已解析 / 外部引用 | 剩余 |
|---|---:|---:|---:|---|
| debug_symbol | 1 | 2 | 7 / 7 | 无 |
| minidump | 4 | 14 | 115 / 116 | android_task_vendor_data_size |
| qcom_ipc_logging | 2 | 20 | 47 / 47 | 无 |

[诊断补丁](../../tools/sm8650/patches/minidump-probe.patch)使用[排队实体数](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/kernel/sched/fair.c#3858)并更正标签，避免把延迟出队的实体都称为可运行任务。读取 WALT 时间戳前检查空间，空间不足时输出 unavailable。空间足够也无法证明 WALT 已启动。Bounce 和 WritebackTmp 两个兼容字段与 [ACK meminfo](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/fs/proc/meminfo.c#126) 保持相同。页面分类改用 [folio 标志](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/page-flags.h#569)，文件 LRU 判断排除 swapbacked。

[DMA 缓冲区迭代器](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/dma-buf/dma-buf.c#66)在前进时转移引用，提前退出要释放当前引用。采用[内核自身的文件判断](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/dma-buf/dma-buf.c#1220)，[名称锁](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/drivers/dma-buf/dma-buf.c#2336)和[持锁 fence 迭代](https://android.googlesource.com/kernel/common/+/9a2b741e393318774a1b39b2dbc293e0415e9219/include/linux/dma-resv.h#294)。候选跳过争用中的 reservation 并限频报告，统计可能不完整。使用指针值作为原有去重哈希的输入，仍可能有哈希冲突。[主机模拟](../../tools/sm8650/minidump_cases.c)验证空列表、原子上下文、忙对象、1 到 1024 字节输出和提前截断时的引用及解锁。真实 panic 上下文的可睡眠性、DMA 列表锁、诊断缓冲生命周期和固件格式仍未验证。没有采集设备数据。

### 当前已核对的内核接口

| 在实际 System.map 中 | 当前 Module.symvers 缺失项 |
|---|---|
| 有 | gunyah_rm_register_platform_ops、gunyah_rm_unregister_platform_ops、__tracepoint_android_rvh_place_entity、sysctl_sched_latency |
| 无，仅存在于隔离候选 | __tracepoint_android_vh_account_process_tick_gran、android_task_vendor_data_size、ufshcd_query_flag_ext |

本表汇总 [Gunyah](gunyah.md)、[调度](sched-probe.md) 和本轮存储路径，按符号名去重。minidump 与 WALT 共用一个空间检查，IPC 的两个厂商导入已有候选提供者。表中七项只代表已经检查的范围。完整主机、ICE、时钟、互连和 IOMMU 仍可能引入其他需求。当前尚未改动 KMI 清单或发起新的 Kleaf 构建。
