/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * CPU cooling device lifecycle for the PJD110 ACK candidate.
 * Based on Qualcomm cpu_hotplug.c and thermal_pause.c.
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2021-2023, Qualcomm Innovation Center, Inc. All rights reserved.
 */
#ifndef WAFFLE_COOLING_H
#define WAFFLE_COOLING_H

#include <linux/cpu.h>
#include <linux/delay.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/thermal.h>
#include <linux/workqueue.h>

/* Each module owns its list. No list changes while CPUHP or workers can run. */
struct cooling_vote {
	struct list_head node;
	struct device_node *np;
	cpumask_t mask;
	char name[THERMAL_NAME_LENGTH];
	struct thermal_cooling_device *cdev;
	struct work_struct registration;
	struct work_struct update;
	bool requested;
	bool applied;
	bool owned;
};

static LIST_HEAD(votes);
static DEFINE_MUTEX(lifecycle_lock);
static int online_state;
static bool stopping;
static bool release_failed;

static int apply_vote(struct cooling_vote *vote, bool on);
static int online_vote(struct cooling_vote *vote);

static void cooling_update(struct work_struct *work)
{
	struct cooling_vote *v = container_of(work, struct cooling_vote, update);
	int ret, retry;
	bool on;

	/* New writes queue another pass. Never sleep with the vote lock held. */
	for (retry = 0; retry <= 5; retry++) {
		on = READ_ONCE(v->requested);
		ret = apply_vote(v, on);
		if (!ret)
			return;
		if ((ret != -EBUSY && ret != -EAGAIN) || retry == 5)
			break;
		msleep(20);
	}
	pr_err("%s: cannot apply state %d (%d)\n", v->name, on, ret);
}

static int cooling_set(struct thermal_cooling_device *cdev, unsigned long state)
{
	struct cooling_vote *v = cdev->devdata;

	if (state > 1)
		return -EINVAL;
	if (READ_ONCE(stopping))
		return -ENODEV;
	WRITE_ONCE(v->requested, !!state);
	/* A hotplug operation must not be pinned to the target CPU. */
	queue_work(system_unbound_wq, &v->update);
	return 0;
}

static int cooling_get(struct thermal_cooling_device *cdev, unsigned long *state)
{
	struct cooling_vote *v = cdev->devdata;

	*state = READ_ONCE(v->applied);
	return 0;
}

static int cooling_max(struct thermal_cooling_device *cdev, unsigned long *state)
{
	*state = 1;
	return 0;
}

static const struct thermal_cooling_device_ops cooling_ops = {
	.get_max_state = cooling_max,
	.get_cur_state = cooling_get,
	.set_cur_state = cooling_set,
};

static void cooling_register(struct work_struct *work)
{
	struct cooling_vote *v = container_of(work, struct cooling_vote, registration);
	struct thermal_cooling_device *cdev;
	bool ready;
	int retry;

	/* Multiple CPUHP calls can requeue the same work during registration. */
	if (READ_ONCE(v->cdev))
		return;
	cpus_read_lock();
	ready = cpumask_subset(&v->mask, cpu_online_mask);
	cpus_read_unlock();
	if (!ready)
		return;

	for (retry = 0; retry <= 5; retry++) {
		if (READ_ONCE(stopping))
			return;
		cdev = thermal_of_cooling_device_register(v->np, v->name, v, &cooling_ops);
		if (!IS_ERR(cdev)) {
			WRITE_ONCE(v->cdev, cdev);
			return;
		}
		if (retry == 5 || (PTR_ERR(cdev) != -EPROBE_DEFER && PTR_ERR(cdev) != -ENOMEM))
			break;
		msleep(20);
	}
	pr_err("%s: cooling registration failed (%ld)\n", v->name, PTR_ERR(cdev));
}

static int cooling_online(unsigned int cpu)
{
	struct cooling_vote *v;
	int ret;

	list_for_each_entry(v, &votes, node) {
		if (!cpumask_test_cpu(cpu, &v->mask))
			continue;
		if (!READ_ONCE(v->cdev)) {
			queue_work(system_highpri_wq, &v->registration);
			continue;
		}
		ret = online_vote(v);
		if (ret)
			return ret;
	}
	return 0;
}

static void cooling_shutdown(void)
{
	struct cooling_vote *v, *next;

	WRITE_ONCE(stopping, true);
	if (online_state > 0)
		cpuhp_remove_state_nocalls(online_state);
	online_state = 0;
	list_for_each_entry(v, &votes, node) {
		cancel_work_sync(&v->registration);
		if (v->cdev)
			thermal_cooling_device_unregister(v->cdev);
		cancel_work_sync(&v->update);
	}
	/* Keep the entire list until overlapping votes have been released. */
	list_for_each_entry(v, &votes, node) {
		WRITE_ONCE(v->requested, false);
		cooling_update(&v->update);
		if (v->applied || v->owned)
			release_failed = true;
	}
	list_for_each_entry_safe(v, next, &votes, node) {
		list_del(&v->node);
		of_node_put(v->np);
	}
}

static int cooling_parse(struct device *dev, struct device_node *np, bool group)
{
	const char *prop = group ? "qcom,cpus" : "qcom,cpu";
	struct of_phandle_iterator it;
	struct cooling_vote *v, *other;
	const char *alias;
	int ret, cpu;

	v = devm_kzalloc(dev, sizeof(*v), GFP_KERNEL);
	if (!v)
		return -ENOMEM;
	if (of_property_count_u32_elems(np, prop) < 1)
		return -EINVAL;

	ret = of_phandle_iterator_init(&it, np, prop, NULL, 0);
	if (ret)
		return ret;
	while (!(ret = of_phandle_iterator_next(&it))) {
		cpu = it.node ? of_cpu_node_to_id(it.node) : -EINVAL;
		if (cpu < 0 || cpumask_test_cpu(cpu, &v->mask)) {
			of_node_put(it.node);
			return -EINVAL;
		}
		cpumask_set_cpu(cpu, &v->mask);
	}
	if (ret != -ENOENT || cpumask_empty(&v->mask) ||
	    (!group && cpumask_weight(&v->mask) != 1))
		return -EINVAL;

	if (!of_property_read_string(np, "qcom,cdev-alias", &alias)) {
		if (!*alias || strscpy(v->name, alias, sizeof(v->name)) < 0)
			return -EINVAL;
	} else if (group) {
		if (snprintf(v->name, sizeof(v->name), "thermal-pause-%lX",
			     cpumask_bits(&v->mask)[0]) >= sizeof(v->name))
			return -EINVAL;
	} else {
		snprintf(v->name, sizeof(v->name), "cpu-hotplug%u", cpumask_first(&v->mask));
	}
	list_for_each_entry(other, &votes, node) {
		if (!strcmp(other->name, v->name) || (!group && cpumask_equal(&v->mask, &other->mask)))
			return -EINVAL;
	}
	v->np = of_node_get(np);
	INIT_WORK(&v->registration, cooling_register);
	INIT_WORK(&v->update, cooling_update);
	list_add_tail(&v->node, &votes);
	return 0;
}

static int cooling_probe(struct platform_device *pdev, bool group)
{
	int ret;

	guard(mutex)(&lifecycle_lock);
	/* A failed release leaves external state that cannot be silently reused. */
	if (release_failed)
		return -EIO;
	if (!list_empty(&votes))
		return -EBUSY;
	WRITE_ONCE(stopping, false);
	for_each_available_child_of_node_scoped(pdev->dev.of_node, child) {
		ret = cooling_parse(&pdev->dev, child, group);
		if (ret)
			goto fail;
	}
	if (list_empty(&votes))
		return -ENODEV;
	ret = cpuhp_setup_state(CPUHP_AP_ONLINE_DYN, KBUILD_MODNAME "/cdev:online",
				cooling_online, NULL);
	if (ret < 0)
		goto fail;
	online_state = ret;
	return 0;
fail:
	cooling_shutdown();
	return ret;
}

static void cooling_remove(struct platform_device *pdev)
{
	guard(mutex)(&lifecycle_lock);
	cooling_shutdown();
}
#endif
