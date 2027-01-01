// SPDX-License-Identifier: GPL-2.0-only
/* Host-only, synthetic registers. Never access a device or use any keys. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t resource_size_t;
typedef uint32_t u32;
struct resource { resource_size_t start, end; const char *name; int flags; };
struct platform_device { struct resource res[4]; };
struct ufs_qcom_host {
	struct resource mcq_cfg;
	void *mcq_sqd, *mcq_vs;
	resource_size_t mcq_cfg_bytes, mcq_sqd_bytes, mcq_vs_bytes;
	u32 mcq_delta;
	bool host_hooks_registered;
};
struct ufshcd_mcq_opr_info_t { unsigned long offset, stride; void *base; };
enum { OPR_SQD, OPR_SQIS, OPR_CQD, OPR_CQIS, OPR_MAX };
enum ufs_notify_change_status { PRE_CHANGE, POST_CHANGE };
struct ufs_hba {
	struct platform_device *dev;
	struct ufs_qcom_host variant;
	struct ufshcd_mcq_opr_info_t mcq_opr[OPR_MAX];
	void *mcq_base;
	unsigned int nr_hw_queues, mcq_capabilities, android_quirks, ahit;
	bool supported;
};
struct scsi_device { struct ufs_hba *host; };
typedef int (*ufshcd_ioctl_fn)(struct scsi_device *, unsigned int, void *);
struct ufs_hba_priv {
	struct ufs_hba hba;
	int ioctl_lock, ahit_lock;
	ufshcd_ioctl_fn variant_ioctl;
	unsigned int ahit_disable_depth;
	unsigned char ahit_tags[256];
};

static int warnings, writes, stop_err, hce_err, irq_off;
static unsigned timer;
#define __user
#define __iomem
#define U8_MAX UINT8_MAX
#define U32_MAX UINT32_MAX
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define to_hba_priv(h) ((struct ufs_hba_priv *)(h))
#define ufshcd_get_variant(h) (&(h)->variant)
#define shost_priv(h) (h)
#define ufshcd_is_auto_hibern8_supported(h) ((h)->supported)
#define READ_ONCE(x) (x)
#define WARN_ON_ONCE(x) ((x) ? (++warnings, 1) : 0)
#define bitmap_empty(p, n) (!memchr((p), 1, (n)))
#define bitmap_zero(p, n) memset((p), 0, (n))
#define __set_bit(n, p) ((p)[n] = 1)
#define __test_and_clear_bit(n, p) ((p)[n] && ((p)[n] = 0, true))
#define spin_lock_irqsave(l, f) do { assert(!*(l)); *(l) = 1; (f) = 1; } while (0)
#define spin_unlock_irqrestore(l, f) do { assert(*(l) && (f)); *(l) = 0; } while (0)
#define down_write(l) do { assert(!*(l)); *(l) = -1; } while (0)
#define up_write(l) do { assert(*(l) == -1); *(l) = 0; } while (0)
#define down_read(l) do { assert(*(l) >= 0); ++*(l); } while (0)
#define up_read(l) do { assert(*(l) > 0); --*(l); } while (0)
enum { REG_AUTO_HIBERNATE_IDLE_TIMER, REG_CONTROLLER_ENABLE, CONTROLLER_DISABLE };
#define ufshcd_writel(h, v, r) do { if ((r) == REG_AUTO_HIBERNATE_IDLE_TIMER) { \
	assert(to_hba_priv(h)->ahit_lock); timer = (v); ++writes; } } while (0)
#define ufshcd_wait_for_register(...) stop_err
#define ufshcd_disable_irq(h) (irq_off = 1)
#define ufshcd_enable_irq(h) (irq_off = 0)
#define ufshcd_vops_hce_enable_notify(h, status) hce_err
#define dev_err(...) ((void)0)

static int fail_hook, hook_count, drained;
static struct ufs_hba *owner;
static int add_hook(int index, struct ufs_hba *h)
{
	assert(index == hook_count && h == owner);
	if (index == fail_hook)
		return -EIO;
	++hook_count;
	return 0;
}
static void drop_hook(int index, struct ufs_hba *h)
{
	assert(--hook_count == index && owner == h);
}
#define register_trace_android_vh_ufs_send_command(fn, h) add_hook(0, h)
#define register_trace_android_vh_ufs_compl_command(fn, h) add_hook(1, h)
#define register_trace_android_vh_ufs_send_uic_command(fn, h) add_hook(2, h)
#define register_trace_android_vh_ufs_check_int_errors(fn, h) add_hook(3, h)
#define register_trace_android_vh_ufs_update_sdev(fn, h) add_hook(4, h)
#define unregister_trace_android_vh_ufs_send_command(fn, h) drop_hook(0, h)
#define unregister_trace_android_vh_ufs_compl_command(fn, h) drop_hook(1, h)
#define unregister_trace_android_vh_ufs_send_uic_command(fn, h) drop_hook(2, h)
#define unregister_trace_android_vh_ufs_check_int_errors(fn, h) drop_hook(3, h)
#define unregister_trace_android_vh_ufs_update_sdev(fn, h) drop_hook(4, h)
#define tracepoint_synchronize_unregister() (++drained)

#define IORESOURCE_MEM 1
#define UFS_MEM_CQIS_VS 8
#define to_platform_device(d) (d)
#define resource_size(r) ((r)->end - (r)->start + 1)
#define check_add_overflow(a, b, result) __builtin_add_overflow(a, b, result)
#define IS_ERR(p) ((p) == (void *)-1)
#define PTR_ERR(p) (-EBUSY)
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define kmalloc(n, gfp) malloc(n)
#define kfree(p) free(p)
#define pr_err(...) ((void)0)
#define print_hex_dump(...) ((void)0)
static unsigned char cfg[0x800], sqd[0x2000], vs[0x10];
static size_t cfg_size, reads;
static int map_fail, maps;
static struct resource *platform_get_resource_byname(struct platform_device *pdev,
						     int type, const char *name)
{
	for (int i = 0; i < 4; ++i)
		if (pdev->res[i].name && !strcmp(name, pdev->res[i].name))
			return &pdev->res[i];
	return NULL;
}
static void *devm_ioremap_resource(struct platform_device *pdev, struct resource *r)
{
	if (++maps == map_fail)
		return (void *)-1;
	if (!strcmp(r->name, "mcq")) {
		assert(r->start == 0x1da0000 && resource_size(r) <= sizeof(cfg));
		cfg_size = resource_size(r);
		return cfg;
	}
	if (!strcmp(r->name, "mcq_sqd"))
		return sqd;
	assert(!strcmp(r->name, "mcq_vs"));
	return vs;
}
static u32 readl(void *p)
{
	uintptr_t a = (uintptr_t)p;
	assert(a - (uintptr_t)cfg <= cfg_size - 4 ||
	       a - (uintptr_t)sqd <= sizeof(sqd) - 4 ||
	       a - (uintptr_t)vs <= sizeof(vs) - 4);
	++reads;
	return 17;
}

#include "controller.inc"

static void test_windows(void)
{
	struct platform_device dev = { .res = {
		{0x1d84000, 0x1d86fff, "ufs_mem"}, {0x1da5000, 0x1da6fff, "mcq_sqd"},
		{0x1da4000, 0x1da400f, "mcq_vs"}, {0}
	} };
	struct ufs_hba h = { .dev = &dev, .nr_hw_queues = 9, .mcq_capabilities = 0xe0 << 16 };
	unsigned long ocqs = 0;

	assert(!ufs_qcom_window_fits(16, 0, 20));
	assert(!ufs_qcom_window_fits(16, 12, UINT64_MAX - 3));
	assert(!ufs_qcom_window_fits(16, 1, 4));
	assert(ufs_qcom_window_fits(16, 12, 4));
	assert(ufs_qcom_op_runtime_config(&h) == -EINVAL);
	assert(ufs_qcom_get_outstanding_cqs(&h, &ocqs) == -EINVAL);
	for (map_fail = 1; map_fail <= 3; map_fail++) {
		maps = 0;
		assert(ufs_qcom_mcq_config_resource(&h) == -EBUSY && !h.mcq_base);
	}
	maps = map_fail = 0;
	assert(!ufs_qcom_mcq_config_resource(&h) && maps == 3);
	assert(cfg_size == 9 * 0x40 && !ufs_qcom_op_runtime_config(&h));
	for (int i = 0; i < OPR_MAX; i++) {
		assert(h.mcq_opr[i].offset == 0x21000 + 0x40 * i);
		assert(h.mcq_opr[i].base == sqd + 0x40 * i && h.mcq_opr[i].stride == 0x100);
	}
	assert(!ufs_qcom_get_outstanding_cqs(&h, &ocqs) && ocqs == 17);
	reads = 0;
	ufs_qcom_dump_mcq_hci_regs(&h);
	assert(reads == (cfg_size + sizeof(sqd) + sizeof(vs)) / 4);
	h.nr_hw_queues = 33;
	assert(ufs_qcom_mcq_config_resource(&h) == -EINVAL);
	h.nr_hw_queues = 32;
	dev.res[3] = (struct resource){0x1da0000, 0x1da07fe, "mcq"};
	assert(ufs_qcom_mcq_config_resource(&h) == -EINVAL);
	dev.res[3].end++;
	assert(!ufs_qcom_mcq_config_resource(&h));
	dev.res[1].end--;
	assert(ufs_qcom_mcq_config_resource(&h) == -EINVAL);
	dev.res[1].end++;
	dev.res[2].end -= 5;
	assert(ufs_qcom_mcq_config_resource(&h) == -EINVAL);
	dev.res[2].name = NULL;
	assert(ufs_qcom_mcq_config_resource(&h) == -ENODEV);
}

static int handler(struct scsi_device *d, unsigned int cmd, void *arg)
{
	assert(to_hba_priv(d->host)->ioctl_lock > 0 && arg == d && cmd == 82);
	return -EFAULT;
}

static void test_lifetime(void)
{
	struct ufs_hba_priv a = {}, b = {};
	struct scsi_device da = {&a.hba}, db = {&b.hba};

	owner = da.host;
	for (fail_hook = 0; fail_hook < 5; ++fail_hook) {
		drained = 0;
		assert(ufs_qcom_register_hooks(owner) == -EIO);
		assert(!owner->variant.host_hooks_registered && !hook_count);
		assert(drained == (fail_hook != 0));
	}
	drained = 0;
	assert(!ufs_qcom_register_hooks(owner) && hook_count == 5);
	ufs_qcom_unregister_hooks(db.host);
	assert(hook_count == 5);
	ufs_qcom_unregister_hooks(owner);
	ufs_qcom_unregister_hooks(owner);
	assert(!hook_count && drained == 1);
	ufshcd_set_variant_ioctl(da.host, handler);
	assert(ufshcd_variant_ioctl(&db, 82, &db) == -EINVAL);
	assert(ufshcd_variant_ioctl(&da, 82, &da) == -EFAULT);
	ufshcd_set_variant_ioctl(da.host, NULL);
	assert(!a.ioctl_lock && ufshcd_variant_ioctl(&da, 82, &da) == -EINVAL);
	hce_err = -ETIMEDOUT;
	assert(ufshcd_notify_hce(da.host, PRE_CHANGE) == 0);
	a.hba.android_quirks = UFSHCD_ANDROID_QUIRK_CHECK_HCE_STATUS;
	assert(ufshcd_notify_hce(da.host, PRE_CHANGE) == hce_err);
	assert(ufshcd_notify_hce(da.host, POST_CHANGE) == hce_err);
}

static void test_ahit(void)
{
	struct ufs_hba_priv p = { .hba = { .supported = true, .ahit = 12 } };
	struct ufs_hba *h = &p.hba;

	ufshcd_ahit_xfer(h, 1, true);
	assert(!writes);
	h->android_quirks = UFSHCD_ANDROID_QUIRK_AHIT_IN_FLIGHT;
	ufshcd_ahit_xfer(h, 1, true);
	ufshcd_ahit_xfer(h, 255, true);
	ufshcd_ahit_xfer(h, 1, false);
	ufshcd_ahit_xfer(h, 1, false);
	assert(writes == 1 && !timer);
	ufshcd_ahit_disable(h);
	h->ahit = 44;
	ufshcd_configure_auto_hibern8(h);
	ufshcd_ahit_xfer(h, 255, false);
	assert(!timer);
	ufshcd_ahit_enable(h);
	assert(timer == 44);
	ufshcd_ahit_xfer(h, 3, true);
	ufshcd_ahit_disable(h);
	stop_err = -EIO;
	ufshcd_hba_stop(h);
	assert(p.ahit_tags[3] && !irq_off);
	stop_err = 0;
	ufshcd_hba_stop(h);
	assert(!p.ahit_tags[3] && p.ahit_disable_depth == 1);
	ufshcd_configure_auto_hibern8(h);
	assert(!timer);
	ufshcd_ahit_enable(h);
	assert(timer == 44);
	ufshcd_ahit_enable(h);
	ufshcd_ahit_xfer(h, 256, true);
	assert(warnings == 2 && !p.ahit_disable_depth && !p.ahit_lock);
}

int main(void)
{
	test_windows();
	test_lifetime();
	test_ahit();
	puts("MCQ windows, five hook rollbacks, ioctl, HCE and AHIT cases passed");
	return 0;
}
