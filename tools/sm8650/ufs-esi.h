/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Adapted from the OnePlus SM8650 and ACK 6.18 drivers/ufs/host/ufs-qcom.c.
 * Copyright (c) 2013-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 */
#include <linux/cpuhotplug.h>
#include <linux/interrupt.h>
#include <linux/kernel_stat.h>
#include <linux/msi.h>
#include <linux/topology.h>

struct ufs_qcom_irq {
	struct ufs_hba *hba;
	unsigned int irq;
	unsigned int idx;
};

static void ufs_qcom_populate_available_cpus(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);
	int cpu, cid;

	for_each_possible_cpu(cpu) {
		cid = topology_cluster_id(cpu);
		if (cid >= 0 && cid < MAX_NUM_CLUSTERS)
			cpumask_set_cpu(cpu, &host->cluster_mask[cid]);
	}
	cpumask_or(&host->esi_high, &host->cluster_mask[CLUSTER_2],
		   &host->cluster_mask[CLUSTER_3]);
}

static void ufs_qcom_set_esi_affinity_hint(struct ufs_qcom_host *host)
{
	const struct cpumask *mid = &host->cluster_mask[CLUSTER_1];
	const struct cpumask *big = &host->cluster_mask[CLUSTER_2];
	unsigned int high = 0, i;

	if (cpumask_empty(mid) && cpumask_empty(&host->esi_high))
		return;

	for (i = 0; i < host->nr_esi; i++) {
		unsigned int irq = host->esi_irqs[i].irq;
		const struct cpumask *mask = mid;
		int ret;

		/* Hints retain a pointer. All three masks live with this host. */
		if (!cpumask_empty(&host->cluster_mask[CLUSTER_3]) || cpumask_empty(mid))
			mask = &host->esi_high;
		else if (!cpumask_empty(big) && i < nr_cpu_ids &&
			 cpumask_test_cpu(i, mid) && high < 3) {
			mask = big;
			high++;
		}
		irq_modify_status(irq, 0, IRQ_NO_BALANCING);
		ret = irq_set_affinity_and_hint(irq, mask);
		if (ret)
			dev_warn(host->hba->dev, "ESI IRQ %u affinity failed: %d\n", irq, ret);
	}
}

static int ufs_qcom_cpu_online(unsigned int cpu, struct hlist_node *node)
{
	struct ufs_qcom_host *host = container_of(node, struct ufs_qcom_host, esi_node);

	ufs_qcom_set_esi_affinity_hint(host);
	return 0;
}

static void ufs_qcom_write_msi_msg(struct msi_desc *desc, struct msi_msg *msg)
{
	struct ufs_hba *hba = dev_get_drvdata(msi_desc_to_dev(desc));

	ufshcd_mcq_config_esi(hba, msg);
}

static irqreturn_t ufs_qcom_mcq_esi_handler(int irq, void *data)
{
	struct ufs_qcom_irq *qi = data;
	struct ufs_hba *hba = qi->hba;
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);

	ufs_qcom_log_str(host, "!,%d,%u\n", irq, qi->idx);
	ufshcd_mcq_write_cqis(hba, 0x1, qi->idx);
	atomic_inc(&host->cqhp_update_pending);
	ufshcd_mcq_poll_cqe_lock(hba, &hba->uhq[qi->idx]);
	atomic_dec(&host->cqhp_update_pending);
	return IRQ_HANDLED;
}

static void ufs_qcom_free_esi_irqs(struct ufs_qcom_host *host)
{
	struct device *dev = host->hba->dev;

	while (host->nr_esi) {
		struct ufs_qcom_irq *qi = &host->esi_irqs[--host->nr_esi];

		irq_update_affinity_hint(qi->irq, NULL);
		irq_modify_status(qi->irq, IRQ_NO_BALANCING, 0);
		devm_free_irq(dev, qi->irq, qi);
	}
	devm_kfree(dev, host->esi_irqs);
	host->esi_irqs = NULL;
	platform_device_msi_free_irqs_all(dev);
}

static void ufs_qcom_exit_esi(struct ufs_qcom_host *host)
{
	cancel_delayed_work_sync(&host->iostack_work);
	if (!host->esi_enabled)
		return;
	cpuhp_state_remove_instance_nocalls(host->esi_state, &host->esi_node);
	cpuhp_remove_multi_state(host->esi_state);
	host->esi_enabled = false;
	ufs_qcom_free_esi_irqs(host);
}

static int ufs_qcom_config_esi(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);
	struct device *dev = hba->dev;
	int nr_irqs, ret, i;

	if (host->esi_enabled)
		return 0;
	if (hba->nr_hw_queues <= hba->nr_queues[HCTX_TYPE_POLL])
		return -EINVAL;
	nr_irqs = hba->nr_hw_queues - hba->nr_queues[HCTX_TYPE_POLL];
	ret = platform_device_msi_init_and_alloc_irqs(dev, nr_irqs, ufs_qcom_write_msi_msg);
	if (ret)
		return ret;
	host->esi_irqs = devm_kcalloc(dev, nr_irqs, sizeof(*host->esi_irqs), GFP_KERNEL);
	if (!host->esi_irqs) {
		platform_device_msi_free_irqs_all(dev);
		return -ENOMEM;
	}
	for (i = 0; i < nr_irqs; i++) {
		struct ufs_qcom_irq *qi = &host->esi_irqs[i];

		qi->hba = hba;
		qi->idx = i;
		qi->irq = msi_get_virq(dev, i);
		if (!qi->irq) {
			ret = -ENXIO;
			goto out_irqs;
		}
		ret = devm_request_irq(dev, qi->irq, ufs_qcom_mcq_esi_handler,
				       IRQF_SHARED, "qcom-mcq-esi", qi);
		if (ret)
			goto out_irqs;
		host->nr_esi++;
	}

	ret = cpuhp_setup_state_multi(CPUHP_AP_ONLINE_DYN, "ufs_qcom:online",
				      ufs_qcom_cpu_online, NULL);
	if (ret < 0)
		goto out_irqs;
	host->esi_state = ret;
	ret = cpuhp_state_add_instance_nocalls(host->esi_state, &host->esi_node);
	if (ret) {
		cpuhp_remove_multi_state(host->esi_state);
		goto out_irqs;
	}

	/* Keep the stock 6.0.0 vector configuration until the other IP revisions are verified. */
	if (host->hw_ver.major == 6 && !host->hw_ver.minor && !host->hw_ver.step)
		ufshcd_writel(hba, ufshcd_readl(hba, REG_UFS_CFG3) | 0x1f000, REG_UFS_CFG3);
	ufshcd_mcq_enable_esi(hba);
	ufs_qcom_set_esi_affinity_hint(host);
	smp_store_release(&host->esi_enabled, true);
	return 0;

out_irqs:
	ufs_qcom_free_esi_irqs(host);
	return ret;
}

#define IOSTACK_WORK_DELAY (10 * HZ)
static void iostack_monitor_work(struct work_struct *work)
{
	struct ufs_qcom_host *host = container_of(to_delayed_work(work),
						 struct ufs_qcom_host, iostack_work);
	struct ufs_hba *hba = host->hba;
	unsigned int i, irqs = 0;

	if (smp_load_acquire(&host->esi_enabled)) {
		for (i = 0; i < host->nr_esi; i++)
			irqs += kstat_irqs_usr(host->esi_irqs[i].irq);
	} else {
		irqs = kstat_irqs_usr(hba->irq);
	}
	pr_err("iostack: irqs = %u, self-block = %u\n", irqs, hba->host->host_self_blocked);
	schedule_delayed_work(&host->iostack_work, IOSTACK_WORK_DELAY);
}

static void ufs_iostack_init(struct ufs_qcom_host *host)
{
	INIT_DELAYED_WORK(&host->iostack_work, iostack_monitor_work);
	schedule_delayed_work(&host->iostack_work, IOSTACK_WORK_DELAY);
}
