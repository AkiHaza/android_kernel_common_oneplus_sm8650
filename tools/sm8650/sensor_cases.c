// SPDX-License-Identifier: GPL-2.0-only
/* Host-only providers for the pinned sensor functions. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int64_t s64;
typedef uint32_t u32;
typedef int spinlock_t;
#define BIT(n) (1U << (n))
#define min(x, y) ((x) < (y) ? (x) : (y))
#define THERMAL_NAME_LENGTH 20
#define pr_warn(...) ((void)0)
#define pr_err(...) ((void)0)
#define kzalloc(n, flags) calloc(1, n)
#define virt_to_phys(ptr) ((uintptr_t)(ptr))
#define spin_lock_init(p) (*(p) = 0)
#define spin_lock_irqsave(p, f) do { (f) = 0; assert(!(*(p))++); } while (0)
#define spin_unlock_irqrestore(p, f) assert(!(f) && --*(p) == 0)
#define smp_load_acquire(p) (*(p))
#define mutex_lock(p) assert(!(*(p))++)
#define mutex_unlock(p) assert(--*(p) == 0)
struct md_region { char name[13]; uintptr_t virt_addr, phys_addr; size_t size; };
static bool md_init_done, enabled;
static int added, released, removed, add_result = 7, remove_result;
static void kfree(void *p) { ++released; free(p); }
static bool msm_minidump_enabled(void) { return enabled; }
static int msm_minidump_add_region(struct md_region *r)
{
	assert(md_init_done && enabled && r->virt_addr == r->phys_addr);
	++added;
	return add_result;
}
static int msm_minidump_remove_region(struct md_region *r)
{
	assert(r->size);
	++removed;
	return remove_result;
}
static int strscpy(char *dst, const char *src, size_t size)
{
	size_t n = strlen(src);

	memcpy(dst, src, min(n, size - 1));
	dst[min(n, size - 1)] = 0;
	return n >= size ? -E2BIG : (int)n;
}

enum { LAST_TEMP_0, LAST_TEMP_15 = 15, TRIP };
struct tsens_features { unsigned valid_bit, last_temp_mask; int last_temp_resolution; bool adc; };
struct tsens_priv { struct tsens_features *feat; unsigned rf[17]; };
struct tsens_sensor { struct tsens_priv *priv; };
static int bus_error;
#define regmap_field_read(r, out) (*(out) = (r), bus_error)
#define regmap_field_read_poll_timeout(r, v, cond, wait, timeout) \
	((v) = (r), bus_error ? bus_error : ((cond) ? 0 : -ETIMEDOUT))
#define code_to_degc(v, s) ((int)(v))
static int sign_extend32(unsigned v, unsigned sign)
{
	int n = v & (BIT(sign + 1) - 1);

	return (n & BIT(sign)) ? n - (int)BIT(sign + 1) : n;
}

enum { BCL_IBAT_RANGE_LVL0, BCL_LVL0 = 5 };
struct bcl_desc {
	bool revision_scaling, one_byte_reg;
	unsigned vcmp_thresh_base, vcmp_thresh_max, ibat_scaling_factor;
};
struct bcl_device {
	struct bcl_desc *desc;
	int dig_major, ana_major, stats[3];
	bool no_bit_shift, ibat_use_qg_adc;
};
struct bcl_peripheral_data {
	int irq_num, state_trans_lock, type;
	bool want_irq, frozen, irq_enabled, wake_enabled;
	struct bcl_device *dev;
};
static int bcl_ibat_ext_ranges[] = { 10 }, battery_config = 20;
#define div_s64(a, b) ((a) / (b))
#define dev_warn_ratelimited(...) ((void)0)
#define BCL_IPC(...) ((void)0)
static int armed, wake, wake_error;
static void enable_irq(int irq) { assert(irq == 3 && !armed++); }
static void disable_irq_nosync(int irq) { assert(irq == 3 && --armed == 0); }
static void bcl_update_clear_stats(int *s) { ++*s; }
static int enable_irq_wake(int irq)
{
	if (wake_error)
		return wake_error;
	assert(irq == 3 && !wake++);
	return 0;
}
static void disable_irq_wake(int irq) { assert(irq == 3 && --wake == 0); }

#include "sensors.inc"

static void history(void)
{
	struct minidump_data *md = thermal_minidump_register("tsens0");
	int i;

	assert(md && !added && !released);
	for (i = 1; i <= 101; ++i) {
		md_init_done = i > 1;
		enabled = i > 2;
		assert(thermal_minidump_update_data(md, "cpu-0", &i) == (i <= 2 ? -EAGAIN : 0));
		assert(md->md_count == (i - 1) % 50 + 1);
	}
	assert(added == 1 && md->temp[0] == 101 && md->temp[49] == 100);
	assert(!strcmp(md->type[0].sensor_type, "cpu-0"));
	remove_result = -EBUSY;
	thermal_minidump_unregister(md);
	assert(removed == 1 && !released);
	remove_result = 0;
	thermal_minidump_unregister(md);
	assert(removed == 2 && released == 1);
	add_result = -EEXIST;
	assert(!thermal_minidump_register("tsens0"));
	assert(!thermal_minidump_register("0123456789abc"));
	md_init_done = false;
	md = thermal_minidump_register("tsens1");
	thermal_minidump_unregister(md);
	assert(removed == 2 && released == 4);
}

static void temperatures(void)
{
	struct tsens_features f = { .valid_bit = TS_valid_bit, .last_temp_resolution = TS_last_temp_resolution };
	struct tsens_priv p = { .feat = &f };
	struct tsens_sensor s = { &p };
	int i, temp = -1;

	assert(tsens_hw_to_mC(&s, 0, &temp) == -ETIMEDOUT && temp == -1);
	bus_error = -EIO;
	assert(tsens_hw_to_mC(&s, 0, &temp) == -EIO && temp == -1);
	bus_error = 0;
	for (i = 0; i < 4096; ++i) {
		p.rf[15] = i | BIT(21) | BIT(19);
		p.rf[TRIP] = i;
		assert(!tsens_hw_to_mC(&s, 15, &temp));
		assert(temp == (i < 2048 ? i : i - 4096) * 100);
		assert(!tsens_hw_to_mC(&s, TRIP, &temp));
		assert(temp == (i < 2048 ? i : i - 4096) * 100);
	}
}

static void battery(void)
{
	struct bcl_desc desc = { true, false, 2250, 3600, BCL_IBAT_SCALING_REV5_NA };
	struct bcl_device b = { .desc = &desc, .no_bit_shift = true, .dig_major = 4 };
	struct bcl_peripheral_data d = { .dev = &b, .type = BCL_LVL0, .want_irq = true };
	int i, v;

	assert(bcl_single_byte(&b));
	b.dig_major = 5;
	for (b.ana_major = 2; b.ana_major <= 3; ++b.ana_major) {
		bool rev5 = b.ana_major == 3;
		int scale = rev5 ? BCL_IBAT_THRESH_SCALING_REV5_UA : BCL_IBAT_SCALING_REV4_UA;

		assert(!bcl_single_byte(&b) && bcl_rev5_scale(&b) == rev5);
		for (i = -32768; i <= 32767; ++i) {
			v = i;
			convert_adc_nu_to_mu_val(&v, bcl_ibat_scale(&b), false);
			assert(v == (s64)i * (rev5 ? 61037 : 366220) / 1000000);
		}
		v = 10000;
		convert_ibat_to_adc_val(&b, &v, scale * 10, false);
		assert(v == (rev5 ? 63 : 106));
		v = 11500;
		convert_ibat_to_adc_val(&b, &v, scale * 10, false);
		assert(v == (rev5 ? 73 : 122));
	}
	assert(bcl_vbat_mv(&b, 0, 64) == 3188);
	assert(bcl_vbat_mv(&b, 1, 0) == 2250 && bcl_vbat_mv(&b, 2, 255) == 3600);
	bcl_sync_irq(&d);
	assert(!armed);
	d.irq_num = 3;
	for (i = 0; i < 128; ++i) {
		d.want_irq = i & 1;
		d.frozen = i & 2;
		wake_error = (i & 4) ? -EIO : 0;
		bcl_sync_irq(&d);
		bcl_sync_irq(&d);
		assert(armed == (d.want_irq && !d.frozen));
		assert(wake == (armed && !wake_error));
	}
	d.frozen = false;
	wake_error = 0;
	bcl_sync_irq(&d);
	bcl_disarm(&d);
	assert(!armed && !wake && !d.irq_num);
}

int main(void)
{
	history();
	temperatures();
	battery();
	puts("PASS: delayed SMEM, 101 samples, release errors, 4096 TSENS codes, 2 x 65536 IBAT codes, VBAT and IRQ transitions");
	return 0;
}
