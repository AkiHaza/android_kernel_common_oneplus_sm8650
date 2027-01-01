// SPDX-License-Identifier: GPL-2.0-only
/* Host-only environment for the functions extracted from the candidate sources. */
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef int64_t s64;
typedef uint64_t u64;
#define unlikely(x) (x)
#define min(x, y) ((x) < (y) ? (x) : (y))
#define max(x, y) ((x) > (y) ? (x) : (y))
#define min_t(t, x, y) min((t)(x), (t)(y))
#define max_t(t, x, y) max((t)(x), (t)(y))
#define mult_frac(x, n, d) ((x) * (n) / (d))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define WARN_ON_ONCE(x) (x)
#define smp_load_acquire(p) (*(p))
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
#define SCHED_CAPACITY_SCALE 1024UL
#define SCHED_CAPACITY_SHIFT 10
#define CONFIG_CFS_BANDWIDTH 1
#define CONFIG_UAG_NONLINEAR_FREQ_CTL 1
#define CONFIG_OPLUS_UAG_USE_TL 1
#define CONFIG_OPLUS_SYSTEM_KERNEL_QCOM 1
#define MAX_RT_PRIO 100

static int fail_step, events, sa_init_error, fbg_init_error;
static void *oplus_task_struct_cachep;
#define kmem_cache_create(...) (fail_step == 1 ? NULL : &events)
#define register_trace_android_vh_free_task(...) (fail_step == 2 ? -EBUSY : 0)
#define register_trace_android_vh_dup_task_struct(...) (fail_step == 3 ? -EIO : 0)
#define unregister_trace_android_vh_free_task(...) (events = 1)
#define tracepoint_synchronize_unregister() (events = 10 * events + 2)
#define kmem_cache_destroy(p) (events = 10 * events + 3)
#define alloc_ots_mem_for_all_threads() (events = 4)
#define __init
#define sched_assist_init_oplus_rq() ((void)0)
#define update_ux_sched_cputopo() ((void)0)
#define register_scheduler_vendor_hooks() (fail_step == 4 ? -EBUSY : 0)
#define sa_boost_init() (fail_step == 5 ? -EEXIST : 0)
#define oplus_sched_assist_proc_init() (fail_step == 6 ? -ENOMEM : 0)
#define profile_event_register(...) (fail_step == 7 ? -EIO : 0)
#define enable_sched_assist(mask) (++events)
#define ux_debug(...) ((void)0)
#define ofb_debug(...) ((void)0)
static struct { int post_handler; } kp;
static int fbg_migrate_task_callback, fbg_android_rvh_schedule_callback;
#define rb_simple_write_handler_post 1
#define fbg_skip_migration 2
#define fbg_android_rvh_schedule_handler 3
#define frame_info_init() (fail_step == 8 ? -ENOMEM : 0)
#define fbg_dbg_init() ((void)0)
#define register_kprobe(p) (fail_step == 9 ? -EBUSY : 0)
#define unregister_kprobe(p) (events = 10 * events + 2)
#define fbg_sysctl_init() (fail_step == 10 ? -ENOMEM : 0)
#define fbg_sysctl_exit() (events = 1)
#define frame_group_init() (fail_step == 11 ? -ENOMEM : 0)
#define register_frame_group_vendor_hooks() (fail_step == 12 ? -EBUSY : 0)
struct walt_task_struct { u64 words[58]; };
static u64 vendor_data_pad[160];
#define android_task_vendor_data_size() sizeof(struct walt_task_struct)
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define WALT_VENDOR_DATA_SIZE_TEST(...) ((void)0)
#define register_trace_android_vh_update_topology_flags_workfn(...) (++events, 0)
#define topology_update_done 1
#define schedule_work(p) (++events)
#define walt_cpufreq_cycle_cntr_driver_register() (++events)
#define walt_gclk_cycle_counter_driver_register() (++events)

struct cgroup_subsys_state { u64 android_vendor_data1[4]; };
struct cftype;
struct cfs_rq { int throttle_count; };
struct sched_entity {
	struct sched_entity *parent;
	struct cfs_rq *cfs_rq;
	bool on_rq, sched_delayed;
};
struct rq { struct task_struct *curr; };
struct task_struct {
	struct rq *rq;
	struct sched_entity se;
	struct cgroup_subsys_state css;
	int on_rq, prio;
	bool idle, scx;
};
static struct rq queues[8];
static int depth;
#define cpu_rq(i) (&queues[i])
#define task_rq(p) ((p)->rq)
#define task_on_rq_queued(p) ((p)->on_rq == 1)
#define walt_is_idle_task(p) ((p)->idle)
#define task_on_scx(p) ((p)->scx)
#define css_tg(s) (s)
#define task_css(p, id) (&(p)->css)
#define rcu_read_lock() (++depth)
#define rcu_read_unlock() assert(--depth >= 0)
#define rcu_dereference(p) (assert(depth), (p))

static const int nr_cpu_ids = 8;
struct cpumask { unsigned int bits; };
#define for_each_possible_cpu(i) for ((i) = 0; (i) < nr_cpu_ids; (i)++)
#define for_each_cpu(i, mask) for_each_possible_cpu(i) if (cpumask_test_cpu(i, mask))
#define cpumask_first(m) __builtin_ctz((m)->bits)
#define cpumask_test_cpu(i, m) (((m)->bits >> (i)) & 1U)
#define cpumask_equal(x, y) ((x)->bits == (y)->bits)
#define cpumask_copy(dst, src) (*(dst) = *(src))
#define to_cpumask(m) (m)
#define per_cpu(v, i) ((v)[i])
struct cpufreq_policy {
	int cpu;
	struct cpumask *related_cpus;
	struct { unsigned int max_freq; } cpuinfo;
};
struct walt_rq { unsigned long cpu_capacity_orig; };
struct walt_sched_cluster {
	int id;
	unsigned long max_possible_freq, walt_internal_freq_limit, max_freq;
	unsigned long pre_smart_freq_capacity;
};
static struct walt_rq walt_rq[8];
static struct walt_sched_cluster cluster;
static struct walt_sched_cluster *current_cluster = &cluster;
static unsigned long capacity[8], hw[8], pressure[8], avg, uag_pressure[8], sa_cap[8];
static bool walt_disabled;
enum { SMART_FREQ, HIGH_PERF_CAP, PARTIAL_HALT_CAP };
static unsigned int freq_cap[3][4];
#define cpu_cluster(i) current_cluster
#define capacity_orig_of(i) walt_rq[i].cpu_capacity_orig
#define arch_scale_cpu_capacity(i) capacity[i]
#define arch_scale_hw_pressure(i) hw[i]
#define cpufreq_get_pressure(i) pressure[i]
#define hw_load_avg(rq) avg
#define oplus_scale_capacity(cpu, raw) (raw)
#define sa_set_cpu_capacity(cpu, v) (sa_cap[cpu] = (v))
#define oplus_cap_systrace_c(...) ((void)0)
#define trace_update_cpu_capacity(...) ((void)0)

struct em_perf_state { unsigned long frequency; };
struct em_perf_domain {
	struct cpumask *cpus;
	int nr_perf_states;
	struct em_perf_state states[3];
};
static struct em_perf_domain *domains[8];
static int pd_count;
#define em_perf_state_from_pd(d) (assert(depth), (d)->states)
#define em_cpu_get(i) domains[i]
#define kcalloc(n, size, flags) calloc(n, size)
#define kfree(p) free(p)
struct uag_gov_policy {
	struct cpufreq_policy *policy;
	int len;
	unsigned int cached_raw_freq, next_freq;
	bool need_freq_update;
};
static unsigned int util_scale = 1024, hw_index;
#define update_util_tl(policy, util) ((void)0)
#define trace_uag_next_freq_info(i, util, idx, freq) ((void)(idx))
#define trace_uag_next_freq_tl(cpu, u, f, n, v) ((void)(f))
#define map_util_freq(u, f, c) mult_frac(u, f, c)

/* Distinct EM and hardware indices. Simulate the CPUFreq lookup, including gaps. */
static unsigned int cpufreq_driver_resolve_freq(struct cpufreq_policy *policy, unsigned int target)
{
	static const unsigned int lut[] = { 300, 0, 0, 600, 0, 1200 };

	for (hw_index = 0; hw_index < sizeof(lut) / sizeof(*lut); hw_index++)
		if (lut[hw_index] && lut[hw_index] >= target)
			return lut[hw_index];
	abort();
}

#include "functions.inc"

static void init_cases(void)
{
	int errors[] = { 0, -ENOMEM, -EBUSY, -EIO, -EBUSY, -EEXIST, -ENOMEM, -EIO,
			 -ENOMEM, -EBUSY, -ENOMEM, -ENOMEM, -EBUSY };

	/* One fresh module environment per injected failure. */
	for (fail_step = 1; fail_step <= 12; fail_step++) {
		int err = errors[fail_step];

		sa_init_error = fbg_init_error = events = 0;
		if (fail_step <= 3) {
			assert(oplus_sched_assist_init() == err);
			assert(events == (fail_step == 1 ? 0 : fail_step == 2 ? 3 : 123));
		} else if (fail_step <= 7) {
			assert(!oplus_sched_assist_init() && events == 4);
			assert(waffle_sa_status() == err && oplus_frame_boost_init() == err);
		} else if (fail_step <= 11) {
			assert(oplus_frame_boost_init() == err);
			assert(events == (fail_step < 10 ? 0 : fail_step == 10 ? 2 : 12));
		} else {
			assert(!oplus_frame_boost_init() && waffle_fbg_status() == err);
			assert(walt_module_init() == err && !events);
		}
		assert(!fbg_migrate_task_callback && !fbg_android_rvh_schedule_callback);
	}
	fail_step = sa_init_error = fbg_init_error = events = 0;
	assert(!oplus_sched_assist_init() && events == 5);
	assert(!oplus_frame_boost_init() && kp.post_handler == 1);
	assert(fbg_migrate_task_callback == 2 && fbg_android_rvh_schedule_callback == 3);
	assert(!walt_module_init() && events == 9);
}

static void pick_cases(void)
{
	struct cfs_rq leaf = {}, group = {};
	struct sched_entity parent = { .cfs_rq = &group, .on_rq = true };
	struct task_struct p = { .rq = cpu_rq(0), .on_rq = 1, .prio = 120,
		.se = { .parent = &parent, .cfs_rq = &leaf, .on_rq = true } };

	assert(waffle_can_pick(cpu_rq(0), &p));
	assert(!waffle_can_pick(cpu_rq(1), &p));
	assert(!waffle_can_pick(cpu_rq(0), NULL));
#define REJECT(field, bad, good) do { field = bad; assert(!waffle_can_pick(cpu_rq(0), &p)); \
		field = good; assert(waffle_can_pick(cpu_rq(0), &p)); } while (0)
	REJECT(p.on_rq, 2, 1);
	REJECT(p.prio, 99, 120);
	REJECT(p.idle, true, false);
	REJECT(p.scx, true, false);
	REJECT(p.se.sched_delayed, true, false);
	REJECT(p.se.on_rq, false, true);
	REJECT(parent.on_rq, false, true);
	REJECT(parent.sched_delayed, true, false);
	REJECT(leaf.throttle_count, 1, 0);
	REJECT(group.throttle_count, 1, 0);
#undef REJECT
}

static void boost_cases(void)
{
	struct task_struct p = {};
	int boost, util;

	queues[0].curr = &p;
	p.css.android_vendor_data1[1] = 77;
	p.css.android_vendor_data1[3] = 42;
	for (boost = -100; boost <= 100; boost++) {
		assert(!sa_boost_write(&p.css, NULL, boost));
		assert(sa_boost_read(&p.css, NULL) == boost);
		for (util = 0; util <= 1024; util++) {
			int margin = boost < 0 ? util : 1024 - util;
			unsigned long expected = util + boost * margin / 100;

			assert(sa_boost_util(0, util) == expected);
		}
		assert(sa_boost_util(0, ULONG_MAX) == sa_boost_util(0, 1024));
	}
	assert(sa_boost_write(&p.css, NULL, -101) == -EINVAL);
	assert(sa_boost_write(&p.css, NULL, 101) == -EINVAL);
	assert(sa_boost_read(&p.css, NULL) == 100);
	assert(p.css.android_vendor_data1[1] == 77 && p.css.android_vendor_data1[3] == 42);
	queues[0].curr = NULL;
}

static void ceilings(void)
{
	struct cpumask mask = { 3 };
	struct cpufreq_policy policy = { .related_cpus = &mask, .cpuinfo = { 2000 } };
	int i;

	walt_disabled = true;
	assert(!walt_uag_ready() && walt_uag_limit(0, 2000) == 2000);
	walt_disabled = false;
	assert(walt_uag_ready());
	cluster.id = MAX_CLUSTERS;
	assert(walt_uag_limit(0, 2000) == 2000);
	cluster.id = 0;
	for (i = 0; i < 3; i++)
		freq_cap[i][0] = 2000;
	for (i = 0; i < 3; i++) {
		freq_cap[i][0] = 700;
		assert(walt_uag_limit(0, 1900) == 700);
		assert(walt_uag_limit(0, 500) == 500);
		freq_cap[i][0] = 0;
		assert(walt_uag_limit(0, 1900) == 0);
		freq_cap[i][0] = 2000;
	}
	capacity[0] = capacity[1] = 1024;
	hw[0] = 200;
	pressure[1] = 350;
	avg = 280;
	walt_uag_soft_limit(&policy, 1000);
	assert(sa_cap[0] == 512 && sa_cap[1] == 512 && !sa_cap[2]);
	walt_uag_soft_limit(&policy, UINT_MAX);
	assert(sa_cap[0] == 744 && sa_cap[1] == 674 && !uag_pressure[0]);
	avg = 100;
	walt_uag_soft_limit(&policy, 1900);
	assert(sa_cap[0] == 824 && hw[0] == 200 && pressure[1] == 350);
	walt_uag_soft_limit(&policy, 0);
	assert(sa_cap[0] == 1 && sa_cap[1] == 1);
	policy.cpuinfo.max_freq = 0;
	walt_uag_soft_limit(&policy, 0);
	assert(!uag_pressure[1] && sa_cap[0] == 824);
}

static void em_cases(void)
{
	struct cpumask masks[] = { { 3 }, { 0x60 }, { 0x80 }, { 0x1c } };
	struct em_perf_domain epss[4] = {};
	int i, cpu;

	assert(alloc_capacity_table() == -EAGAIN);
	for (i = 0; i < 4; i++) {
		epss[i] = (struct em_perf_domain){ &masks[i], 3, { {300}, {600}, {1200} } };
		for_each_cpu(cpu, &masks[i]) {
			domains[cpu] = &epss[i];
			capacity[cpu] = 640 + 128 * i;
		}
	}
	assert(!alloc_capacity_table() && pd_count == 4 && !init_capacity_table());
	for_each_possible_cpu(cpu) {
		struct cpufreq_policy p = { cpu, domains[cpu]->cpus, {1200} };
		struct uag_gov_policy sg = { .policy = &p, .len = pd_get_nr_caps(cpu) };
		unsigned long scale = 17;

		assert(sg.len == 3 && uag_opp_index(&sg, 600) == 1);
		assert(uag_opp_index(&sg, 601) == -EINVAL);
		assert(pd_get_opp_capacity(cpu, 1) == capacity[cpu] / 2);
		assert(pd_get_opp_capacity(cpu, -1) == capacity[cpu]);
		assert(!pd_get_cpu_freq(cpu, 3));
		assert(get_next_freq(&sg, 0, capacity[cpu]) == 300 && hw_index == 0);
		assert(get_next_freq(&sg, capacity[cpu] / 2, capacity[cpu]) == 600 && hw_index == 3);
		assert(get_next_freq(&sg, 1025, capacity[cpu]) == 1200 && hw_index == 5);
		nlopp_arch_set_freq_scale(NULL, p.related_cpus, 601, 1200, &scale);
		assert(scale == 17);
		nlopp_arch_set_freq_scale(NULL, p.related_cpus, 600, 1200, &scale);
		assert(scale == 512);
	}
	free_capacity_table();
	epss[1].states[1].frequency = 300;
	assert(!alloc_capacity_table() && init_capacity_table() == -EINVAL);
	free_capacity_table();
	epss[1].nr_perf_states = 0;
	assert(alloc_capacity_table() == -EINVAL && !pd_capacity_tbl);
}

int main(void)
{
	init_cases();
	pick_cases();
	boost_cases();
	ceilings();
	em_cases();
	assert(!depth);
	puts("PASS: initialization, EEVDF selection, boosts, pressure, four domains and sparse LUT (host simulation)");
	return 0;
}
