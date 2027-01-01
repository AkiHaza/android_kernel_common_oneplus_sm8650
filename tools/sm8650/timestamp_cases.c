// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the exact candidate functions with synthetic scheduler data. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdatomic.h>

typedef uint64_t u64;
struct walt_task_struct { u64 prefix[5], last_sleep_ts, gap, last_enqueued_ts; };
struct task_struct { struct walt_task_struct walt; };
static u64 vendor_data_pad[160];
static unsigned int accesses, capacity, warnings;
static bool walt_disabled = true;
static atomic_bool md_walt_ready;

static unsigned int android_task_vendor_data_size(void) { return capacity; }
static struct walt_task_struct *android_task_vendor_data(struct task_struct *task)
{
	accesses++;
	assert(task);
	return &task->walt;
}

#define IS_REACHABLE(x) 1
#define IS_ENABLED(x) 1
#define READ_ONCE(x) (x)
#define smp_store_release(p, v) atomic_store_explicit(p, v, memory_order_release)
#define smp_load_acquire(p) atomic_load_explicit(p, memory_order_acquire)
#define pr_warn(...) (++warnings)
#include "timestamps.inc"

int main(void)
{
	struct task_struct first = { .walt = { .last_enqueued_ts = 111, .last_sleep_ts = 222 } };
	struct task_struct second = { .walt = { .last_enqueued_ts = 0, .last_sleep_ts = UINT64_MAX } };
	unsigned int size = sizeof(first.walt);
	unsigned int q = offsetof(struct walt_task_struct, last_enqueued_ts);
	unsigned int s = offsetof(struct walt_task_struct, last_sleep_ts);
	u64 a = 1, b = 2;

	assert(!md_walt_times(NULL, &a, &b) && a == 1 && b == 2);
	capacity = size;
	walt_publish_timestamps(0);
	assert(!md_walt_times(NULL, &a, &b));
	walt_disabled = false;
	walt_publish_timestamps(-EIO);
	assert(!md_walt_times(NULL, &a, &b) && !accesses && !warnings);
	for (unsigned int n = 0; n < size; n++)
		assert(qcom_minidump_walt_ready(n, size, q, s) == -ENOSPC);
	assert(qcom_minidump_walt_ready(sizeof(vendor_data_pad) + 1, size, q, s) == -ENOSPC);
	assert(qcom_minidump_walt_ready(size, size - 1, q, s) == -EINVAL);
	assert(qcom_minidump_walt_ready(size, size, s, q) == -EINVAL);
	assert(qcom_minidump_walt_ready(size, size, q, s + 8) == -EINVAL);
	capacity--;
	walt_publish_timestamps(0);
	assert(warnings == 1 && !md_walt_times(NULL, &a, &b) && !accesses);
	capacity++;
	walt_publish_timestamps(0);
	assert(md_walt_times(&first, &a, &b) && a == 111 && b == 222);
	assert(md_walt_times(&second, &a, &b) && a == 0 && b == UINT64_MAX);
	first.walt.last_sleep_ts++;
	capacity = sizeof(vendor_data_pad);
	walt_publish_timestamps(0);
	assert(md_walt_times(&first, &a, &b) && a == 111 && b == 223);
	assert(accesses == 3 && warnings == 1);
	puts("PASS: WALT init order, failed setup, task size, offsets and timestamp access (simulation)");
	return 0;
}
