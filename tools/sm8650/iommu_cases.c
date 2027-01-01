// SPDX-License-Identifier: GPL-2.0-only
/* Host-only mock for the pinned range parser, bitmap allocator and MSI setup. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <arpa/inet.h>

typedef uint32_t u32, __be32;
typedef uint64_t u64, dma_addr_t;
#define U64_MAX UINT64_MAX
#define kfree free
#define kcalloc(n, sz, flag) (oom ? NULL : calloc(n, sz))
#define sort(a, n, size, cmp, swap) qsort(a, n, size, cmp)
#define max_t(t, a, b) ((t)(a) > (t)(b) ? (t)(a) : (t)(b))
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define DMA_MAPPING_ERROR UINT64_MAX
#define DMA_ATTR_SKIP_CPU_SYNC 1
#define IS_ALIGNED(x, n) (!((x) & ((n) - 1)))
#define unlikely(x) (x)
#define IOMMU_DOMAIN_UNMANAGED 1
#define IOMMU_COOKIE_NONE 0
#define PAGES (1U << 20)
static bool oom;
static u64 of_read_number(const __be32 *p, int n)
{
	u64 val = 0;
	while (n--)
		val = (val << 32) | ntohl(*p++);
	return val;
}
struct property { const void *value; int length; };
struct device_node {
	int na, ns, refs;
	struct property pool, geometry;
	struct device_node *group;
	int msi_count;
	u32 msi;
};
struct device { struct device_node *of_node; };
struct iova_range;
#define SZ_4G (1ULL << 32)
#define min(a, b) min_t(u64, a, b)
#define max(a, b) max_t(u64, a, b)
#define of_n_addr_cells(n) ((n)->na)
#define of_n_size_cells(n) ((n)->ns)
#define dev_err(dev, ...) ((void)0)
#define pr_err(...) ((void)0)
#define of_property_present(n, p) ((n)->msi_count != 0)
#define of_property_count_u32_elems(n, p) ((n)->msi_count)
static int of_property_read_u32(struct device_node *node, const char *key, u32 *val)
{
	assert(!strcmp(key, "qcom,iommu-msi-size"));
	*val = node->msi;
	return 0;
}
static struct device_node *of_node_get(struct device_node *np)
{
	if (np)
		np->refs++;
	return np;
}
static void of_node_put(struct device_node *np)
{
	if (np)
		assert(--np->refs >= 0);
}
static void put_node(struct device_node **np) { of_node_put(*np); }
#define __free(n) __attribute__((cleanup(put_node)))
static struct device_node *of_parse_phandle(struct device_node *n, const char *key, int idx)
{
	assert(!strcmp(key, "qcom,iommu-group") && !idx);
	return of_node_get(n->group);
}
static const struct property *of_find_property(struct device_node *n, const char *key, int *len)
{
	assert(!strcmp(key, "qcom,iommu-dma-addr-pool"));
	return n->pool.value ? &n->pool : NULL;
}
static const void *of_get_property(struct device_node *n, const char *key, int *len)
{
	assert(!strcmp(key, "qcom,iommu-geometry"));
	*len = n->geometry.length;
	return n->geometry.value;
}
static int modern;
static int get_iova_range_from_iommu_addresses(struct device *d, struct iova_range *r, u64 max_iova)
{
	modern++;
	return -ENODEV;
}
struct iommu_domain { int type, cookie_type; };
struct dma_fast_smmu_mapping {
	u64 base, size, num_4k_pages, next_start;
	unsigned char *bitmap, *clean_bitmap;
	bool have_stale_tlbs;
	struct iommu_domain *domain;
	void *pgtbl_ops;
};
static unsigned char bits[PAGES], clean[PAGES];
static unsigned int flushes, calls;
static int cookie_error;
static u64 cookie;
static int iommu_get_msi_cookie(struct iommu_domain *domain, u64 base)
{
	calls++;
	cookie = base;
	if (!cookie_error)
		domain->cookie_type = 1;
	return cookie_error;
}
static int get_order(u64 size)
{
	unsigned int order = 0;
	while ((4096ULL << order) < size)
		order++;
	return order;
}
static void bitmap_set(unsigned char *map, u64 first, u64 n)
{
	assert(first < PAGES && n && n <= PAGES - first);
	memset(map + first, 1, n);
}
static void bitmap_clear(unsigned char *map, u64 first, u64 n)
{
	assert(first < PAGES && n && n <= PAGES - first);
	memset(map + first, 0, n);
}
#define bitmap_copy memcpy
static u64 bitmap_find_next_zero_area(unsigned char *map, u64 size,
				      u64 start, u64 len, u64 mask)
{
	assert(len && size <= PAGES);
	for (;;) {
		u64 i;
		start = (start + mask) & ~mask;
		if (start + len > size)
			return start + len;
		for (i = 0; i < len && !map[start + i]; i++) {}
		if (i == len)
			return start;
		start += i + 1;
	}
}
static void iommu_flush_iotlb_all(struct iommu_domain *domain) { flushes++; }
static void av8l_fast_clear_stale_ptes(void *ops, u64 first, u64 last, bool skip)
{
	assert(last >= first);
}
#include "iommu.inc"

static int stop(void *arg, u64 first, u64 last) { return -ENOMEM; }

int main(void)
{
	struct qcom_dma_pool pool = {};
	struct iommu_domain dom = { .type = IOMMU_DOMAIN_UNMANAGED };
	struct device_node dt = { .na = 1, .ns = 1, .msi_count = 1, .msi = 4096 };
	struct device_node group = { .na = 1, .ns = 1 };
	struct device dev = { .of_node = &dt };
	struct dma_fast_smmu_mapping fast = {
		.size = 1ULL << 32, .num_4k_pages = PAGES,
		.bitmap = bits, .clean_bitmap = clean, .domain = &dom,
	};
	__be32 ufs[] = { htonl(4096), htonl(0xfffff000U) };
	__be32 split[] = { htonl(0x4000), htonl(0x2000), 0, htonl(0x2000) };
	__be32 top[] = { htonl(UINT32_MAX), htonl(UINT32_MAX), 0, htonl(1) };
	u64 addr, start, end;
	__be32 small[] = { htonl(0x40000000), htonl(0x10000000) };

	assert(!qcom_iommu_get_fast_iova_range(&dev, &start, &end));
	assert(start == 0 && end == UINT32_MAX && modern == 1 && !dt.refs);
	dt.pool = (struct property){ ufs, sizeof(ufs) };
	assert(!qcom_iommu_get_fast_iova_range(&dev, &start, &end));
	assert(start == 0 && end == UINT32_MAX && modern == 1 && !dt.refs);
	dt.group = &group;
	group.geometry = group.pool = (struct property){ small, sizeof(small) };
	assert(!qcom_iommu_get_fast_iova_range(&dev, &start, &end));
	assert(start == 0x40000000 && end == 0x4fffffff && !dt.refs && !group.refs);
	group.geometry.length--;
	assert(qcom_iommu_get_fast_iova_range(&dev, &start, &end) == -EINVAL);
	assert(!group.refs);
	group.na = group.ns = 2;
	group.pool = (struct property){ top, sizeof(top) };
	assert(qcom_iommu_get_fast_iova_range(&dev, &start, &end) == -ERANGE);
	assert(!group.refs && modern == 1);
	dt.group = NULL;

	assert(!qcom_pool_gaps(&pool, stop, NULL));
	assert(qcom_pool_parse(ufs, 0, 1, 1, &pool) == -EINVAL);
	assert(qcom_pool_parse(ufs, 7, 1, 1, &pool) == -EINVAL);
	assert(qcom_pool_parse(ufs, 8, 0, 2, &pool) == -EINVAL);
	assert(qcom_pool_parse(ufs, 8, 1, 3, &pool) == -EINVAL);
	oom = true;
	assert(qcom_pool_parse(ufs, sizeof(ufs), 1, 1, &pool) == -ENOMEM);
	oom = false;
	assert(!qcom_pool_parse(ufs, sizeof(ufs), 1, 1, &pool));
	assert(pool.count == 1 && pool.ranges->first == 4096 && pool.ranges->last == UINT32_MAX);
	assert(qcom_pool_gaps(&pool, stop, NULL) == -ENOMEM);
	assert(!qcom_pool_gaps(&pool, fast_smmu_reserve_gap, &fast));
	free(pool.ranges);
	assert(bits[0] && clean[0] && !bits[1] && !clean[PAGES - 1]);
	fast_smmu_reserve_gap(&fast, MSI_IOVA_BASE, MSI_IOVA_BASE + MSI_IOVA_LENGTH - 1);
	assert(bits[0x8000] && bits[0x80ff] && !bits[0x8100]);
	dt.msi_count = 0;
	assert(!fast_smmu_reserve_msi_iova(&dev, &fast) && !calls);
	dt.msi_count = 2;
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -EINVAL);
	dt.msi_count = 1;
	dt.msi = 0;
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -EINVAL);
	dt.msi = 4097;
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -EINVAL);
	dt.msi = 4096;
	dom.type = 2;
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -EINVAL && !calls);
	dom.type = IOMMU_DOMAIN_UNMANAGED;
	assert(!fast_smmu_reserve_msi_iova(&dev, &fast) && cookie == 4096 && bits[1]);
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -EINVAL && calls == 1);
	assert(__fast_smmu_alloc_iova(&fast, 0, 4096) == 8192);
	fast.next_start = PAGES - 1;
	assert(__fast_smmu_alloc_iova(&fast, 0, 4096) == 0xfffff000ULL);
	assert(__fast_smmu_alloc_iova(&fast, 0, 4096) == 0x3000);
	dom.cookie_type = 0;
	fast.base = 0x40000000;
	fast.size = 4096;
	fast.num_4k_pages = 1;
	fast.next_start = 0;
	bits[0] = clean[0] = 0;
	fast_smmu_reserve_gap(&fast, 0, fast.base - 1);
	fast_smmu_reserve_gap(&fast, fast.base + fast.size, U64_MAX);
	assert(!bits[0] && !clean[0]);
	cookie_error = -ENOMEM;
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -ENOMEM);
	assert(!bits[0] && clean[0] && fast.have_stale_tlbs);
	addr = __fast_smmu_alloc_iova(&fast, 0, 4096);
	assert(addr == fast.base && flushes == 1 && !fast.have_stale_tlbs);
	assert(fast_smmu_reserve_msi_iova(&dev, &fast) == -ENOSPC && calls == 2);

	memset(bits, 0, sizeof(bits));
	memset(clean, 0, sizeof(clean));
	fast.base = 0;
	fast.size = 0x10000;
	fast.num_4k_pages = 16;
	assert(!qcom_pool_parse(split, sizeof(split), 1, 1, &pool));
	assert(!qcom_pool_gaps(&pool, fast_smmu_reserve_gap, &fast));
	free(pool.ranges);
	assert(!bits[0] && !bits[1] && bits[2] && bits[3] && !bits[4] && !bits[5]);
	assert(bits[6] && bits[15] && !bits[16] && !memcmp(bits, clean, sizeof(bits)));
	split[0] = htonl(0x1000);
	assert(qcom_pool_parse(split, sizeof(split), 1, 1, &pool) == -EINVAL);
	split[1] = 0;
	assert(qcom_pool_parse(split, sizeof(split), 1, 1, &pool) == -EINVAL);
	assert(!qcom_pool_parse(top, sizeof(top), 2, 2, &pool));
	assert(pool.ranges->last == U64_MAX);
	free(pool.ranges);
	top[3] = htonl(2);
	assert(qcom_pool_parse(top, sizeof(top), 2, 2, &pool) == -EINVAL);
	assert(!dt.refs && !group.refs);
	puts("PASS: UFS 4G pool, MSI, bitmap wrap, gaps, bounds, stale TLB and error paths (simulation)");
	return 0;
}
