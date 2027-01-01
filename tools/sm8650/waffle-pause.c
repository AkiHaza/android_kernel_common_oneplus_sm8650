// SPDX-License-Identifier: GPL-2.0-only
/*
 * PJD110 thermal pause, derived from Qualcomm thermal_pause.c.
 * Copyright (c) 2021, The Linux Foundation. All rights reserved.
 */
#include "waffle-cooling.h"
#include <linux/sched/walt.h>
#include <linux/thermal_pause.h>
#include <asm/cpufeature.h>

static BLOCKING_NOTIFIER_HEAD(thermal_pause_notifier);
static DEFINE_MUTEX(pause_lock);
static cpumask_t paused;

void thermal_pause_notifier_register(struct notifier_block *n)
{
	blocking_notifier_chain_register(&thermal_pause_notifier, n);
}
EXPORT_SYMBOL_GPL(thermal_pause_notifier_register);

void thermal_pause_notifier_unregister(struct notifier_block *n)
{
	blocking_notifier_chain_unregister(&thermal_pause_notifier, n);
}
EXPORT_SYMBOL_GPL(thermal_pause_notifier_unregister);

const struct cpumask *thermal_paused_cpumask(void)
{
	return &paused;
}
EXPORT_SYMBOL_GPL(thermal_paused_cpumask);

static int online_vote(struct cooling_vote *v)
{
	return 0;
}

static int apply_vote(struct cooling_vote *vote, bool on)
{
	struct cooling_vote *v;
	cpumask_t target, delta, request;
	int cpu, ret;

	/* WALT has one PAUSE_THERMAL bit per CPU, not one per cooling device. */
	guard(mutex)(&pause_lock);
	if (vote->applied == on)
		return 0;
	cpumask_clear(&target);
	list_for_each_entry(v, &votes, node) {
		if (v == vote ? on : v->applied)
			cpumask_or(&target, &target, &v->mask);
	}
	if (on)
		cpumask_andnot(&delta, &target, &paused);
	else
		cpumask_andnot(&delta, &paused, &target);

	if (!cpumask_empty(&delta)) {
		/* Check WALT's reserved CPU before it can modify part of a group. */
		cpu = cpumask_first(system_32bit_el0_cpumask());
		if (on && cpu < nr_cpu_ids && cpumask_test_cpu(cpu, &delta))
			return -EINVAL;

		/* WALT may clear CPUs already handled by a different client. */
		cpumask_copy(&request, &delta);
		ret = on ? walt_pause_cpus(&request, PAUSE_THERMAL) :
			   walt_resume_cpus(&request, PAUSE_THERMAL);
		if (ret)
			return ret;
	}
	WRITE_ONCE(vote->applied, on);
	cpumask_copy(&paused, &target);
	for_each_cpu(cpu, &delta)
		blocking_notifier_call_chain(&thermal_pause_notifier, on, (void *)(long)cpu);
	return 0;
}

static int thermal_pause_probe(struct platform_device *pdev)
{
	return cooling_probe(pdev, true);
}

static const struct of_device_id thermal_pause_match[] = {
	{ .compatible = "qcom,thermal-pause" },
	{}
};
MODULE_DEVICE_TABLE(of, thermal_pause_match);

static struct platform_driver thermal_pause_driver = {
	.probe = thermal_pause_probe,
	.remove = cooling_remove,
	.driver = {
		.name = KBUILD_MODNAME,
		.of_match_table = thermal_pause_match,
	},
};
module_platform_driver(thermal_pause_driver);
MODULE_DESCRIPTION("Qualcomm WALT thermal pause cooling devices");
MODULE_LICENSE("GPL v2");
