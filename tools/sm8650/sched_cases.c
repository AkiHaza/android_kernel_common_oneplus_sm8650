// SPDX-License-Identifier: GPL-2.0-only
/* Host-only inputs and observers for the real candidate functions in functions.inc. */
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include "constants.inc"

typedef uint64_t u64;
typedef int64_t s64;
#define S64_MAX INT64_MAX
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define min(x, y) ((x) < (y) ? (x) : (y))
#define max(x, y) ((x) > (y) ? (x) : (y))
#define max_t(t, x, y) max((t)(x), (t)(y))
#define mult_frac(x, n, d) ((x) * (n) / (d))
#define check_mul_overflow __builtin_mul_overflow
#define unlikely(x) (x)
#define per_cpu(v, i) ((v)[i])
#define CONFIG_OPLUS_FEATURE_VT_CAP 1
#define IS_ENABLED(x) (x)
#define CONFIG_OPLUS_SCHED_GROUP_OPT 1
#define pr_err(...) ((void)0)
#define trace_printk(...) ((void)0)

static unsigned int task_vendor_bytes, hooks, work, drivers;
static int hook_result, topology_update_done = 1;
struct walt_task_struct { u64 words[58]; };
static u64 vendor_data_pad[160];
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define WALT_VENDOR_DATA_SIZE_TEST(...) ((void)0)
#define register_trace_android_vh_update_topology_flags_workfn(...) (++hooks, hook_result)
#define schedule_work(p) (++work)
#define walt_cpufreq_cycle_cntr_driver_register() (++drivers)
#define walt_gclk_cycle_counter_driver_register() (++drivers)

struct file;
#define __user
#define copy_from_user(dst, src, n) (memcpy(dst, src, n), 0)
static char *strstrip(char *s)
{
	char *end;

	while (isspace((unsigned char)*s))
		s++;
	end = s + strlen(s);
	while (end != s && isspace((unsigned char)end[-1]))
		*--end = 0;
	return s;
}
static int lock_depth;
#define mutex_lock(p) assert(++lock_depth == 1)
#define mutex_unlock(p) assert(--lock_depth == 0)
static int kstrtoint(const char *s, int base, int *out)
{
	char *end;
	long v = strtol(s, &end, base);

	if (end == s || (*end && strcmp(end, "\n")))
		return -EINVAL;
	if (v > INT_MAX || v < INT_MIN)
		return -ERANGE;
	*out = v;
	return 0;
}

static int clusters[OPLUS_CPUS], eas_opt_enable, walt_disabled;
static unsigned int nr_cpu_ids = OPLUS_CPUS;
static unsigned long sa_capacity[OPLUS_CPUS], real_cpu_cap[OPLUS_CPUS];
static int oplus_cap_multiple[OPLUS_CLUSTERS], nr_oplus_cap_multiple[OPLUS_CLUSTERS];
static int back_cap[OPLUS_CLUSTERS];
static unsigned long freq_pressure, hw_pressure, avg_pressure;
struct walt_rq { unsigned long cpu_capacity_orig; };
struct walt_sched_cluster {
	unsigned long walt_internal_freq_limit, max_freq, max_possible_freq;
	unsigned long pre_smart_freq_capacity;
};
static struct walt_rq walt_rq[OPLUS_CPUS];
static struct walt_sched_cluster cluster0 = { 2000, 2000, 2000, 0 };
#define topology_cluster_id(cpu) clusters[cpu]
#define arch_scale_cpu_capacity(cpu) 1024UL
#define arch_scale_hw_pressure(cpu) hw_pressure
#define cpufreq_get_pressure(cpu) freq_pressure
#define hw_load_avg(rq) avg_pressure
#define cpu_cluster(cpu) (&cluster0)
#define capacity_orig_of(cpu) walt_rq[cpu].cpu_capacity_orig
#define oplus_cap_systrace_c(...) ((void)0)
#define trace_update_cpu_capacity(...) ((void)0)
#define get_entry_instr(...) ((void)0)
#define update_instruction_data(...) ((void)0)

struct task_struct { int ux; };
struct cfs_rq { int idle, cpu; };
struct sched_entity {
	struct cfs_rq *my_q;
	struct task_struct task;
	bool sched_delayed, rel_deadline;
	u64 vruntime, deadline;
};
static int sa_adjust_group_enable = 1, eas_opt_debug_enable;
static unsigned int sysctl_sched_latency = 6000000;
static struct {
	u64 adjust_std_vtime_slice;
	struct { unsigned long vtime_compensate; } group_param[4];
} group_adjust = { 75, {{200}} };
#define entity_is_task(se) (!(se)->my_q)
#define oplus_entity_is_task entity_is_task
#define cpu_of(rq) ((rq)->cpu)
#define rq_of(q) (q)
#define task_of(se) (&(se)->task)
#define test_task_ux(t) ((t)->ux)
#define get_grp_adinfo(t) 0

static unsigned int jiffies, global_debug_enabled, events;
static bool irq, vtime;
static u64 user_ns, sys_ns, idle_ns, stolen;
static struct { struct task_struct *idle; } rq;
#define TICK_NSEC 4000000ULL
#define HARDIRQ_OFFSET 1
#define irq_count() HARDIRQ_OFFSET
#define this_rq() (&rq)
#define tick_gran_state_systrace_c(...) ((void)0)
#define trace_android_vh_account_process_tick_gran(u, t) \
	android_vh_account_process_tick_gran_handler(NULL, u, t)
#define vtime_accounting_enabled_this_cpu() vtime
#define trace_android_vh_account_task_time(...) (++events)
#define irqtime_enabled() irq
static int irq_ticks;
#define irqtime_account_process_tick(p, u, n) (irq_ticks += (n))
#define steal_account_process_time(x) stolen
#define account_user_time(p, ns) (user_ns += (ns))
#define account_system_time(p, offset, ns) (sys_ns += (ns))
#define account_idle_time(ns) (idle_ns += (ns))

#include "functions.inc"

static void storage(void)
{
	for (task_vendor_bytes = 0; task_vendor_bytes < sizeof(struct walt_task_struct);
	     task_vendor_bytes++)
		assert(walt_module_init() == -ENOSPC);
	assert(!hooks && !drivers && !work);
	hook_result = -ENOMEM;
	assert(walt_module_init() == -ENOMEM);
	assert(hooks == 1 && !work && !drivers);
	hook_result = 0;
	assert(!walt_module_init() && hooks == 2 && work == 1 && drivers == 2);
	task_vendor_bytes = sizeof(vendor_data_pad);
	topology_update_done = 0;
	assert(!walt_module_init() && hooks == 3 && work == 1 && drivers == 4);
}

static ssize_t ratios(const char *s)
{
	return proc_oplus_cap_write(NULL, s, strlen(s), NULL);
}

static void capacity(void)
{
	unsigned long cap = 800;

	assert(sa_cpu_capacity(0) == 1024);
	assert(ratios("-1") == 2 && ratios("125 90 100 100 110") == 18);
	assert(ratios(" 125\t90\n") == 8 && oplus_cap_multiple[4] == 110);
	assert(ratios(" \n") == -EINVAL);
	assert(nr_oplus_cap_multiple[0] == 901 && back_cap[0] == 819);
	assert(ratios("120 0") == -ERANGE && oplus_cap_multiple[0] == 125);
	assert(ratios("102 bad") == -EINVAL && oplus_cap_multiple[0] == 125);
	assert(ratios("1 2 3 4 5 6") == -E2BIG && oplus_cap_multiple[0] == 125);
	assert(ratios("2147483647") == -ERANGE && ratios("") == -EINVAL);
	assert(ratios("-2") == -ERANGE && !lock_depth);
	assert(oplus_scale_capacity(OPLUS_CPUS, 777) == 777);
	hw_pressure = 128;
	freq_pressure = 160;
	avg_pressure = 100;
	android_rvh_update_cpu_capacity(NULL, 0, &cap);
	assert(real_cpu_cap[0] == 864 && sa_cpu_capacity(0) == 864 && cap == 800);
	eas_opt_enable = 1;
	android_rvh_update_cpu_capacity(NULL, 0, &cap);
	assert(real_cpu_cap[0] == 864 && sa_cpu_capacity(0) == 1080 && cap == 1016);
	cluster0.walt_internal_freq_limit = 1000;
	cap = 800;
	android_rvh_update_cpu_capacity(NULL, 0, &cap);
	assert(real_cpu_cap[0] == 512 && sa_cpu_capacity(0) == 640 && cap == 576);
	clusters[0] = -1;
	assert(oplus_scale_capacity(0, 512) == 512);
	clusters[0] = OPLUS_CLUSTERS;
	assert(oplus_scale_capacity(0, 512) == 512);
	clusters[0] = 0;
	hw_pressure = 1100;
	android_rvh_update_cpu_capacity(NULL, 0, &cap);
	assert(!real_cpu_cap[0] && sa_cpu_capacity(0) == 1 && cap == 1);
	walt_disabled = 1;
	cap = 321;
	android_rvh_update_cpu_capacity(NULL, 0, &cap);
	assert(cap == 321);
}

static void placement(void)
{
	struct cfs_rq q = {0};
	struct sched_entity se = { .vruntime = 3000000, .deadline = 3700000 };
	u64 base = 8000000;

	assert(ENQUEUE_INITIAL == ENQUEUE_WAKEUP_SYNC);
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_INITIAL, &base);
	assert(se.vruntime == 3000000);
	se.sched_delayed = true;
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_WAKEUP, &base);
	assert(se.vruntime == 3000000);
	se.sched_delayed = false;
	se.rel_deadline = true;
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_WAKEUP, &base);
	assert(se.vruntime == 3000000);
	se.rel_deadline = false;
	se.task.ux = 1;
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_WAKEUP, &base);
	assert(se.vruntime == 3000000);
	se.task.ux = 0;
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_WAKEUP | ENQUEUE_WAKEUP_SYNC, &base);
	assert(se.vruntime == 1125000 && se.deadline - se.vruntime == 700000);
	group_adjust.adjust_std_vtime_slice = UINT64_MAX;
	android_rvh_place_entity_handler(NULL, &q, &se, ENQUEUE_WAKEUP, &base);
	assert(se.vruntime == 1125000);
	se.my_q = &q;
	place_group(NULL, &q, &se, ENQUEUE_INITIAL, &base);
	assert(se.vruntime == 1125000);
	place_group(NULL, &q, &se, ENQUEUE_WAKEUP | ENQUEUE_WAKEUP_SYNC, &base);
	assert(se.vruntime == 6500000 && se.deadline - se.vruntime == 700000);
	assert(ratios("-1") == 2 && oplus_cap_multiple[0] == 100);
}

static void accounting(void)
{
	struct task_struct task = {0};

	for (jiffies = 1; jiffies <= 6; jiffies++)
		account_process_tick(&task, 1);
	assert(user_ns == 6 * TICK_NSEC && events == 2);
	irq = true;
	for (jiffies = 7; jiffies <= 9; jiffies++)
		account_process_tick(&task, 0);
	assert(irq_ticks == 3 && events == 3);
	global_debug_enabled = DEBUG_DYNAMIC_HZ;
	account_process_tick(&task, 0);
	assert(irq_ticks == 4);
	irq = false;
	stolen = TICK_NSEC + 1;
	account_process_tick(&task, 0);
	assert(!sys_ns);
	stolen = 100;
	account_process_tick(&task, 0);
	assert(sys_ns == TICK_NSEC - 100);
	rq.idle = &task;
	account_process_tick(&task, 0);
	assert(idle_ns == TICK_NSEC - 100);
	vtime = true;
	account_process_tick(&task, 1);
	assert(user_ns == 6 * TICK_NSEC);
}

int main(void)
{
	storage();
	capacity();
	placement();
	accounting();
	puts("PASS: storage, ratios, capacity, EEVDF and tick accounting (host simulation only)");
	return 0;
}
