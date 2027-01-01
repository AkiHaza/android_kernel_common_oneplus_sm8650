// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2023, Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Adapted from OnePlusOSS/android_kernel_oneplus_sm8650,
 * b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb, kernel/sched/walt/penalty.c.
 */
#include <linux/delay.h>
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/sched.h>
#include <linux/sysctl.h>
#include <linux/timekeeping.h>
#include <trace/hooks/sched.h>

#define ENABLE_SCHED		(BIT(0) | BIT(1))
#define MAX_KEY_TASK		2
#define INACTIVE_NS		(5ULL * NSEC_PER_SEC)
#define MAX_SLEEP_NS		2000000ULL
#define MIN_SLEEP_NS		200000ULL
#define FRAME_MARGIN_NS		100000ULL

struct penalty_status {
	pid_t pid;
	u64 count;
	u64 last_yield;
	u64 deadline;
	u64 sleep_ns;
	u64 yield_total;
};

static DEFINE_RAW_SPINLOCK(penalty_lock);
static struct penalty_status tasks[MAX_KEY_TASK];
static int __read_mostly sched_auto_penalty;
static int penalty_max = 128;
static int target_pid;
static int fps;
static int penalty_headroom = FRAME_MARGIN_NS;
static atomic64_t yield_ns_total = ATOMIC64_INIT(0);
static atomic64_t yield_cnt_total = ATOMIC64_INIT(0);

/* Preserve the two most frequent yielders, aging out inactive slots. */
static struct penalty_status *penalty_slot(pid_t pid, u64 now)
{
	struct penalty_status *victim = &tasks[0];
	int i;

	for (i = 0; i < MAX_KEY_TASK; i++) {
		struct penalty_status *p = &tasks[i];

		if (p->count && p->pid == pid)
			return p;
		if (p->last_yield && now - p->last_yield > INACTIVE_NS)
			p->count = 1;
		if (p->count <= victim->count)
			victim = p;
	}

	*victim = (struct penalty_status) { .pid = pid, .count = 1 };
	return victim;
}

static void penalty_before_yield(void *unused, long *skip)
{
	struct penalty_status *p;
	unsigned long flags;
	u64 start, elapsed, sleep_ns, sleep_us, frame_ns;
	int rate, pid;

	/* WALT can already have handled this yield on the same hook. */
	if (*skip || !(READ_ONCE(sched_auto_penalty) & ENABLE_SCHED))
		return;

	rate = READ_ONCE(fps);
	pid = READ_ONCE(target_pid);
	if (!rate || (pid && pid != current->tgid))
		return;

	frame_ns = div_u64(NSEC_PER_SEC, rate);
	raw_spin_lock_irqsave(&penalty_lock, flags);
	start = ktime_get_ns();
	p = penalty_slot(current->pid, start);
	p->count++;
	if (p->last_yield && start - p->last_yield > MAX_SLEEP_NS) {
		p->sleep_ns = start - p->last_yield;
		p->deadline = p->last_yield + frame_ns - FRAME_MARGIN_NS;
	}
	p->sleep_ns = clamp_t(u64, p->sleep_ns >> 1, MIN_SLEEP_NS, MAX_SLEEP_NS);
	sleep_ns = max_t(u64, p->sleep_ns, READ_ONCE(penalty_headroom));
	sleep_ns = min(sleep_ns, p->deadline > start ? p->deadline - start : 0);
	raw_spin_unlock_irqrestore(&penalty_lock, flags);

	sleep_us = div_u64(sleep_ns, NSEC_PER_USEC);
	if (sleep_us) {
		*skip = 1;
		usleep_range_state(sleep_us, sleep_us, TASK_IDLE);
	}

	/* Sleeping may have evicted the slot or migrated this task. */
	raw_spin_lock_irqsave(&penalty_lock, flags);
	elapsed = ktime_get_ns() - start;
	p = penalty_slot(current->pid, start + elapsed);
	p->last_yield = start + elapsed;
	p->yield_total += elapsed;
	raw_spin_unlock_irqrestore(&penalty_lock, flags);

	atomic64_add(elapsed, &yield_ns_total);
	atomic64_inc(&yield_cnt_total);
}

static const struct ctl_table penalty_table[] = {
	{
		.procname	= "sched_auto_penalty",
		.data		= &sched_auto_penalty,
		.maxlen		= sizeof(sched_auto_penalty),
		.mode		= 0664,
		.proc_handler	= proc_dointvec_minmax,
		.extra1		= SYSCTL_ZERO,
		.extra2		= &penalty_max,
	},
};

struct penalty_param {
	struct kobj_attribute attr;
	int *value;
	int maximum;
};

static ssize_t param_show(struct kobject *kobj, struct kobj_attribute *attr,
			  char *buf)
{
	struct penalty_param *param = container_of(attr, struct penalty_param, attr);

	return sysfs_emit(buf, "%d\n", READ_ONCE(*param->value));
}

static ssize_t param_store(struct kobject *kobj, struct kobj_attribute *attr,
			   const char *buf, size_t count)
{
	struct penalty_param *param = container_of(attr, struct penalty_param, attr);
	int ret, value;

	ret = kstrtoint(buf, 0, &value);
	if (ret)
		return ret;
	if (value < 0 || value > param->maximum)
		return -ERANGE;
	WRITE_ONCE(*param->value, value);
	return count;
}

#define PENALTY_PARAM(field, limit)					\
	{ .attr = __ATTR(field, 0664, param_show, param_store),		\
	  .value = &(field), .maximum = (limit) }

static struct penalty_param params[] = {
	PENALTY_PARAM(penalty_headroom, INT_MAX),
	PENALTY_PARAM(fps, 240),
	PENALTY_PARAM(target_pid, INT_MAX),
};

static struct attribute *penalty_attrs[] = {
	&params[0].attr.attr,
	&params[1].attr.attr,
	&params[2].attr.attr,
	NULL,
};

static const struct attribute_group penalty_group = {
	.name = "parameters",
	.attrs = penalty_attrs,
};

static int __init penalty_init(void)
{
	struct ctl_table_header *header;
	struct kobject *root;
	int ret;

	header = register_sysctl("walt", penalty_table);
	if (!header)
		return -ENOMEM;

	root = kobject_create_and_add("sched_penalty", kernel_kobj);
	if (!root) {
		ret = -ENOMEM;
		goto unregister_table;
	}
	ret = sysfs_create_group(root, &penalty_group);
	if (ret)
		goto put_root;

	/* Restricted hooks have no unregister API. Register last and stay loaded. */
	ret = register_trace_android_rvh_before_do_sched_yield(penalty_before_yield, NULL);
	if (!ret)
		return 0;

	sysfs_remove_group(root, &penalty_group);
put_root:
	kobject_put(root);
unregister_table:
	unregister_sysctl_table(header);
	return ret;
}
module_init(penalty_init);

MODULE_DESCRIPTION("QTI WALT optimization module");
MODULE_LICENSE("GPL v2");
MODULE_SOFTDEP("post: sched-walt");
MODULE_SOFTDEP("post: msm_performance");
