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
