// SPDX-License-Identifier: GPL-2.0-only
/*
 * PJD110 hotplug cooling, derived from Qualcomm cpu_hotplug.c.
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2021-2023, Qualcomm Innovation Center, Inc. All rights reserved.
 */
#include "waffle-cooling.h"

static int online_vote(struct cooling_vote *v)
{
	/* Never reject rollback of an offlining operation still in progress. */
	if (READ_ONCE(v->requested) && READ_ONCE(v->applied))
		return -EBUSY;
	return 0;
}

static int apply_vote(struct cooling_vote *v, bool on)
{
	unsigned int cpu = cpumask_first(&v->mask);
	int ret;

	/* Only this vote's worker changes ownership. CPUHP must be free to run. */
	if (on) {
		if (v->applied && !cpu_online(cpu))
			return 0;
		WRITE_ONCE(v->applied, false);
		ret = remove_cpu(cpu);
		if (ret < 0)
			return ret;
		/* device_offline returns 1 for a CPU already offline elsewhere. */
		v->owned = !ret || v->owned;
		WRITE_ONCE(v->applied, true);
		/* An external online could have raced the publication above. */
		if (cpu_online(cpu)) {
			WRITE_ONCE(v->applied, false);
			return -EAGAIN;
		}
		return 0;
	} else if (v->owned) {
		ret = add_cpu(cpu);
		if (ret < 0)
			return ret;
		v->owned = false;
	}
	WRITE_ONCE(v->applied, false);
	return 0;
}

static int cpu_hot_probe(struct platform_device *pdev)
{
	return cooling_probe(pdev, false);
}

static const struct of_device_id cpu_hot_match[] = {
	{ .compatible = "qcom,cpu-hotplug" },
	{}
};
MODULE_DEVICE_TABLE(of, cpu_hot_match);

static struct platform_driver cpu_hot_driver = {
	.probe = cpu_hot_probe,
	.remove = cooling_remove,
	.driver = {
		.name = KBUILD_MODNAME,
		.of_match_table = cpu_hot_match,
	},
};
module_platform_driver(cpu_hot_driver);
MODULE_DESCRIPTION("Qualcomm CPU hotplug cooling devices");
MODULE_LICENSE("GPL");
