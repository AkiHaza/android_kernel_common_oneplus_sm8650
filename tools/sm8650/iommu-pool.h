/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SM8650_IOMMU_POOL_H
#define SM8650_IOMMU_POOL_H

#include <linux/device.h>
#include <linux/of.h>
#include <linux/slab.h>
#include <linux/sort.h>

/* Inclusive endpoints allow a pool to contain the last byte of the aperture. */
struct qcom_pool_range {
	u64 first, last;
};

struct qcom_dma_pool {
	struct qcom_pool_range *ranges;
	unsigned int count;
};

static inline int qcom_pool_cmp(const void *a, const void *b)
{
	const struct qcom_pool_range *x = a, *y = b;

	return (x->first > y->first) - (x->first < y->first);
}

static inline int qcom_pool_parse(const __be32 *p, int len, int na, int ns,
				  struct qcom_dma_pool *pool)
{
	struct qcom_pool_range *ranges;
	unsigned int i, count;

	if (!p || len <= 0 || na < 1 || na > 2 || ns < 1 || ns > 2 ||
	    len % ((na + ns) * sizeof(*p)))
		return -EINVAL;

	count = len / ((na + ns) * sizeof(*p));
	ranges = kcalloc(count, sizeof(*ranges), GFP_KERNEL);
	if (!ranges)
		return -ENOMEM;
	for (i = 0; i < count; i++, p += na + ns) {
		u64 first = of_read_number(p, na);
		u64 size = of_read_number(p + na, ns);

		if (!size || size - 1 > U64_MAX - first)
			goto invalid;
		ranges[i].first = first;
		ranges[i].last = first + (size - 1);
	}
	sort(ranges, count, sizeof(*ranges), qcom_pool_cmp, NULL);
	for (i = 1; i < count; i++)
		if (ranges[i].first <= ranges[i - 1].last)
			goto invalid;
	pool->ranges = ranges;
	pool->count = count;
	return 0;
invalid:
	kfree(ranges);
	return -EINVAL;
}

/* The caller owns pool->ranges on success. Missing property means no restriction. */
static inline int qcom_pool_read(struct device *dev, struct qcom_dma_pool *pool)
{
	struct device_node *node;
	const struct property *prop;
	int ret = 0;

	*pool = (struct qcom_dma_pool){};
	if (!dev->of_node)
		return 0;
	node = of_parse_phandle(dev->of_node, "qcom,iommu-group", 0);
	if (!node)
		node = of_node_get(dev->of_node);
	prop = of_find_property(node, "qcom,iommu-dma-addr-pool", NULL);
	if (prop)
		ret = qcom_pool_parse(prop->value, prop->length, of_n_addr_cells(node),
				      of_n_size_cells(node), pool);
	of_node_put(node);
	return ret;
}

typedef int (*qcom_gap_fn)(void *arg, u64 first, u64 last);

static inline int qcom_pool_gaps(const struct qcom_dma_pool *pool, qcom_gap_fn emit, void *arg)
{
	u64 next = 0;
	unsigned int i;
	int ret;

	for (i = 0; i < pool->count; i++) {
		const struct qcom_pool_range *r = &pool->ranges[i];

		if (next < r->first) {
			ret = emit(arg, next, r->first - 1);
			if (ret)
				return ret;
		}
		if (r->last == U64_MAX)
			return 0;
		next = r->last + 1;
	}
	return pool->count ? emit(arg, next, U64_MAX) : 0;
}

#endif
