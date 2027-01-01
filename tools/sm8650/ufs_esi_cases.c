// SPDX-License-Identifier: GPL-2.0-only
/* Host-only MSI, CPU hotplug and IRQ ownership tests. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

struct cpumask { unsigned int bits; };
struct hlist_node { int dummy; };
struct device { int dummy; };
struct ufs_hba {
	struct device *dev;
	struct ufs_qcom_host *variant;
	unsigned int nr_hw_queues, nr_queues[1];
};
struct ufs_qcom_irq {
	struct ufs_hba *hba;
	unsigned int irq, idx;
};
struct ufs_qcom_host {
	struct ufs_hba *hba;
	struct cpumask cluster_mask[4], esi_high;
	struct ufs_qcom_irq *esi_irqs;
	struct hlist_node esi_node;
	struct { int major, minor, step; } hw_ver;
	unsigned int nr_esi;
	int esi_state;
	bool esi_enabled;
};

enum { CLUSTER_0, CLUSTER_1, CLUSTER_2, CLUSTER_3, MAX_NUM_CLUSTERS };
enum { IRQ_NO_BALANCING = 1, HCTX_TYPE_POLL = 0, nr_cpu_ids = 8 };
static int topology[] = { -1, 0, 1, 1, 2, 2, 3, 5 };
static struct ufs_qcom_irq *installed[3];
static const struct cpumask *hints[3];
static int domain, hotplug, instance, enabled, active, attempts, cancel, step;
static int missing_vector, fail_request;
static unsigned reg;

#define ufshcd_get_variant(h) ((h)->variant)
#define for_each_possible_cpu(i) for ((i) = 0; (i) < nr_cpu_ids; (i)++)
#define topology_cluster_id(i) topology[i]
#define cpumask_set_cpu(i, mask) ((mask)->bits |= 1U << (i))
#define cpumask_or(out, a, b) ((out)->bits = (a)->bits | (b)->bits)
#define cpumask_empty(m) (!(m)->bits)
#define cpumask_test_cpu(i, m) (((m)->bits >> (i)) & 1)
#define irq_modify_status(n, clr, set) assert(installed[(n) - 100])
#define irq_set_affinity_and_hint(n, m) (hints[(n) - 100] = (m), 0)
#define irq_update_affinity_hint(n, m) (hints[(n) - 100] = (m))
#define dev_warn(...) ((void)0)
#define container_of(p, type, field) ((type *)((char *)(p) - offsetof(type, field)))
#define platform_device_msi_init_and_alloc_irqs(d, n, fn) alloc_domain(n)
#define platform_device_msi_free_irqs_all(d) free_domain(d)
#define devm_kcalloc(d, n, size, flags) (step == 2 ? NULL : calloc(n, size))
#define devm_kfree(d, p) free(p)
#define msi_get_virq(d, i) ((i) == missing_vector ? 0 : (100 + (i)))
#define devm_request_irq(d, n, fn, flags, name, data) request_irq(n, data)
#define devm_free_irq(d, n, data) free_irq(n, data)
#define cpuhp_setup_state_multi(s, name, up, down) (step == 3 ? -ENOSPC : (hotplug = 19))
#define cpuhp_state_add_instance_nocalls(s, n) (step == 4 ? -EIO : (instance = (s), 0))
#define cpuhp_state_remove_instance_nocalls(s, n) do { assert(instance == (s)); instance = 0; } while (0)
#define cpuhp_remove_multi_state(s) do { assert(!instance && hotplug == (s)); hotplug = 0; } while (0)
#define cancel_delayed_work_sync(w) (cancel++)
#define ufshcd_writel(h, v, r) (reg = (v))
#define ufshcd_readl(h, r) (reg)
#define ufshcd_mcq_enable_esi(h) (enabled++)
#define smp_store_release(p, v) (*(p) = (v))

static int alloc_domain(int n)
{
	assert(!domain && n == 3);
	attempts++;
	if (step == 1)
		return -ENOSPC;
	domain = n;
	return 0;
}

static void free_domain(struct device *d)
{
	assert(d && domain == 3 && !active && !hotplug && !instance);
	domain = 0;
}

static int request_irq(unsigned int irq, struct ufs_qcom_irq *qi)
{
	assert(qi->idx == active && qi->irq == irq && irq == 100 + active);
	if (active == fail_request)
		return -EBUSY;
	installed[active++] = qi;
	return 0;
}

static void free_irq(unsigned int irq, struct ufs_qcom_irq *qi)
{
	assert(!instance && !hotplug && active > 0);
	active--;
	assert(irq == 100 + active && !hints[active] && installed[active] == qi);
	installed[active] = NULL;
}

#include "esi.inc"

static void check_empty(struct ufs_qcom_host *h)
{
	assert(!domain && !instance && !hotplug && !active);
	assert(!h->esi_enabled && !h->esi_irqs && !h->nr_esi);
}

int main(void)
{
	struct device dev = { 0 };
	struct ufs_qcom_host host = { .hw_ver = { 6, 0, 0 } };
	struct ufs_hba hba = { &dev, &host, 1, { 1 } };

	host.hba = &hba;
	ufs_qcom_populate_available_cpus(&hba);
	assert(host.esi_high.bits == 0x70 && host.cluster_mask[1].bits == 0x0c);
	assert(ufs_qcom_config_esi(&hba) == -EINVAL && !attempts);
	hba.nr_hw_queues = 4;
	missing_vector = fail_request = -1;
	for (step = 1; step <= 4; step++) {
		assert(ufs_qcom_config_esi(&hba) < 0);
		check_empty(&host);
	}
	step = 0;
	for (int i = 0; i < 3; i++) {
		missing_vector = i;
		assert(ufs_qcom_config_esi(&hba) == -ENXIO);
		check_empty(&host);
		missing_vector = -1;
		fail_request = i;
		assert(ufs_qcom_config_esi(&hba) == -EBUSY);
		check_empty(&host);
		fail_request = -1;
	}
	assert(!enabled && !reg && attempts == 10);
	assert(!ufs_qcom_config_esi(&hba) && !ufs_qcom_config_esi(&hba));
	assert(enabled == 1 && reg == 0x1f000 && attempts == 11 && instance == 19);
	assert(!ufs_qcom_cpu_online(7, &host.esi_node));
	for (int i = 0; i < 3; i++)
		assert(hints[i] == &host.esi_high && installed[i]->hba == &hba);
	ufs_qcom_exit_esi(&host);
	check_empty(&host);
	host.cluster_mask[3].bits = 0;
	host.esi_high = host.cluster_mask[2];
	host.hw_ver.step = 1;
	reg = 0;
	assert(!ufs_qcom_config_esi(&hba) && !reg);
	assert(hints[0] == &host.cluster_mask[1] && hints[2] == &host.cluster_mask[2]);
	ufs_qcom_exit_esi(&host);
	check_empty(&host);
	assert(cancel == 2);
	puts("PASS: ESI vectors, IRQ identity, hotplug, persistent hints and teardown (simulation)");
	return 0;
}
