// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the extracted routines against memory-backed clock and proc mocks. */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "storage_types.inc"

#define READ_ONCE(x) (x)
#define BIT(n) (1U << (n))
#define GFP_KERNEL 0
#define S_IRUGO 0444
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
#define strscpy(dst, src, size) snprintf(dst, size, "%s", src)
#define IS_ERR_OR_NULL(p) (!(p))
#define mb() ((void)0)
#define udelay(n) assert((n) == 1)
typedef uint32_t u32;
struct clk_hw { int regmap; };
struct clk_regmap_ops { int (*set_flags)(struct clk_hw *, unsigned long); };
struct clk_regmap { struct clk_hw hw; struct clk_regmap_ops *ops; u32 *regmap; };
struct clk_branch { struct clk_regmap clkr; u32 halt_reg; };
struct clk { struct clk_hw *hw; };
#define __clk_get_hw(clk) ((clk)->hw)
#define clk_is_regmap_clk(hw) ((hw)->regmap)
#define to_clk_regmap(hw) ((struct clk_regmap *)(hw))
#define to_clk_branch(hw) ((struct clk_branch *)(hw))
static int write_error;
static int regmap_update_bits(u32 *word, u32 reg, u32 mask, u32 val)
{
	assert(reg == 0x80);
	if (write_error)
		return write_error;
	*word = (*word & ~mask) | (val & mask);
	return 0;
}

struct proc_dir_entry { void *data; };
static struct proc_dir_entry parent, result, *g_parent = &parent;
static int device_node_fops, device_node_for_ufsplus_fops;
static int fail_at, alloc_calls, live, proc_error;
static char ddr_vendor_size[1024];

static void *kzalloc(size_t len, int flags)
{
	if (++alloc_calls == fail_at)
		return NULL;
	void *p = calloc(1, len);
	assert(p);
	live++;
	return p;
}

static void kfree(void *p)
{
	if (p)
		live--;
	free(p);
}

static struct proc_dir_entry *proc_create_data(char *name, int mode,
		struct proc_dir_entry *root, int *ops, void *p)
{
	assert(root == &parent && name && mode == 0444);
	assert(ops == &device_node_fops || ops == &device_node_for_ufsplus_fops);
	if (proc_error)
		return NULL;
	result.data = p;
	return &result;
}

#include "storage_functions.inc"

int main(void)
{
	struct clk_regmap_ops ops = { clk_branch2_set_flags };
	u32 word = 0x80200021;
	struct clk_branch b = { .clkr = { { 1 }, &ops, &word }, .halt_reg = 0x80 };
	struct clk clk = { &b.clkr.hw };
	int hpb = 0, tw = 1;
	char version[] = "12345678901234567890123456789012";

	assert(!qcom_clk_set_flags(&clk, CLKFLAG_RETAIN_MEM));
	assert(word == (0x80200021 | BIT(14)));
	assert(!qcom_clk_set_flags(&clk, CLKFLAG_RETAIN_PERIPH));
	assert(!qcom_clk_set_flags(&clk, CLKFLAG_PERIPH_OFF_SET));
	assert(word == (0x80200021 | BIT(14) | BIT(13) | BIT(12)));
	assert(!qcom_clk_set_flags(&clk, CLKFLAG_NORETAIN_PERIPH));
	assert(!qcom_clk_set_flags(&clk, CLKFLAG_PERIPH_OFF_CLEAR));
	assert(!qcom_clk_set_flags(&clk, CLKFLAG_NORETAIN_MEM));
	assert(word == 0x80200021);
	assert(qcom_clk_set_flags(&clk, 100) == -EINVAL);
	write_error = -EIO;
	assert(qcom_clk_set_flags(&clk, CLKFLAG_RETAIN_MEM) == -EIO);
	clk.hw->regmap = 0;
	assert(qcom_clk_set_flags(&clk, CLKFLAG_RETAIN_MEM) == -EINVAL);
	assert(word == 0x80200021);

	for (int i = 1; i <= 3; i++) {
		alloc_calls = 0;
		fail_at = i;
		assert(register_device_proc("ufs", version, "vendor") == -ENOMEM);
		assert(!live);
	}
	fail_at = 0;
	proc_error = 1;
	assert(register_device_proc("ufs", version, "vendor") == -EINVAL);
	assert(register_device_proc_for_ufsplus("ufsplus_status", &hpb, &tw) == -EINVAL);
	assert(!live);
	proc_error = 0;
	assert(!register_device_proc("ufs", version, "vendor"));
	struct manufacture_info *info = result.data;
	version[0] = '0';
	assert(info->version[0] == '1' && strlen(info->version) == 31);
	assert(!strcmp(info->name, "ufs") && !strcmp(info->manufacture, "vendor"));
	kfree(info->version);
	kfree(info->manufacture);
	kfree(info);

	assert(register_device_proc_for_ufsplus("ufsplus_status", NULL, &tw) == -EINVAL);
	assert(!register_device_proc_for_ufsplus("ufsplus_status", &hpb, &tw));
	struct ufsplus_snapshot *snap = result.data;
	hpb = 1;
	tw = 0;
	assert(snap->hpb_status == 0 && snap->tw_status == 1);
	kfree(snap);
	assert(!live);

	strcpy(ddr_vendor_size, "6|16");
	assert(get_mr_value(DDR_MR5) == 6 && get_mr_value(DDR_SIZE_CASE) == 16);
	strcpy(ddr_vendor_size, "1|9|2|5|12");
	assert(get_mr_value(DDR_MR6) == 9 && get_mr_value(DDR_SIZE_CASE) == 12);
	strcpy(ddr_vendor_size, "1|2|3|4|5|6");
	assert(get_mr_value(DDR_MR5) == 0);
	memset(ddr_vendor_size, '1', sizeof(ddr_vendor_size) - 1);
	assert(get_mr_value(DDR_SIZE_CASE) == 0);
	puts("Clock masks, error propagation, proc ownership, rollback and DDR cases passed (simulation)");
	return 0;
}
