// SPDX-License-Identifier: GPL-2.0-only
/* Host simulation. All operations on CPUs and the cooling framework stay local. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned int cpumask_t;
struct list_head { int unused; };
struct work_struct { bool queued; };
struct thermal_cooling_device { void *devdata; };

#define THERMAL_NAME_LENGTH 20
#define nr_cpu_ids 8
#define PAUSE_THERMAL 2
#define EPROBE_DEFER 517
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define guard(x) (void)
#define pause_lock dummy
#define container_of(p, type, field) ((type *)((char *)(p) - offsetof(type, field)))
#define cpumask_first(p) (*(p) ? __builtin_ctz(*(p)) : nr_cpu_ids)
#define cpumask_test_cpu(c, p) ((*(p) >> (c)) & 1)
#define cpumask_empty(p) (!*(p))
#define cpumask_clear(p) (*(p) = 0)
#define cpumask_or(d, a, b) (*(d) = *(a) | *(b))
#define cpumask_andnot(d, a, b) (*(d) = *(a) & ~*(b))
#define cpumask_copy(d, s) (*(d) = *(s))
#define cpumask_subset(a, b) (!(*(a) & ~*(b)))
#define for_each_cpu(c, p) for ((c) = 0; (c) < 8; ++(c)) if (cpumask_test_cpu(c, p))
#define list_for_each_entry(v, head, field) for ((v) = first; (v) < first + count; (v)++)
#define list_for_each_entry_safe(v, next, head, field) \
	for ((v) = first; (v) < first + count && ((next) = (v) + 1); (v) = (next))
#define system_32bit_el0_cpumask() (&reserved)
#define cpu_online(c) cpumask_test_cpu(c, &online)
#define cpu_online_mask (&online)
#define msleep(ms) do { assert((ms) == 20); sleeps++; } while (0)
#define queue_work(wq, w) ((w)->queued = true)
#define cancel_work_sync(w) ((w)->queued = false)
#define pr_err(...) errors++
#define cpus_read_lock() ((void)0)
#define cpus_read_unlock() ((void)0)
#define cpuhp_remove_state_nocalls(s) assert((s) > 0)
#define of_node_put(np) ((void)0)
#define list_del(n) deleted++
#define IS_ERR(p) ((intptr_t)(p) < 0)
#define PTR_ERR(p) ((long)(p))
#define thermal_of_cooling_device_register(np, name, v, ops) register_device(v)
#define thermal_cooling_device_unregister(p) unregistered++
#define blocking_notifier_call_chain(head, on, data) notify(on, (int)(intptr_t)(data))

static struct cooling_vote *first;
static struct thermal_cooling_device device;
static cpumask_t paused, hardware, notified, reserved, online;
static int dummy, count, attempts, failures, sleeps, errors, online_state;
static int registrations, unregistered, deleted, removed, added;
static bool stopping, release_failed, hot, race;

static struct thermal_cooling_device *register_device(void *v)
{
	registrations++;
	if (failures) {
		failures--;
		return (void *)(intptr_t)-EPROBE_DEFER;
	}
	device.devdata = v;
	return &device;
}

static void notify(bool on, int cpu)
{
	assert(cpumask_test_cpu(cpu, &paused) == on);
	assert(cpumask_test_cpu(cpu, &notified) != on);
	notified ^= 1u << cpu;
}

static int walt_call(cpumask_t *mask, int client, bool on)
{
	attempts++;
	assert(client == PAUSE_THERMAL && *mask);
	assert(on ? !(hardware & *mask) : (hardware & *mask) == *mask);
	unsigned int changed = *mask;

	*mask = 0; /* Provider may consume the entire input. */
	if (failures) {
		failures--;
		return -EAGAIN;
	}
	hardware ^= changed;
	return 0;
}
#define walt_pause_cpus(p, c) walt_call(p, c, true)
#define walt_resume_cpus(p, c) walt_call(p, c, false)

static int remove_cpu(unsigned int cpu)
{
	removed++;
	if (failures) {
		failures--;
		return -EBUSY;
	}
	if (!cpu_online(cpu))
		return 1;
	if (race)
		race = false;
	else
		online &= ~(1u << cpu);
	return 0;
}

static int add_cpu(unsigned int cpu)
{
	added++;
	if (failures) {
		failures--;
		return -EBUSY;
	}
	if (cpu_online(cpu))
		return 1;
	online |= 1u << cpu;
	return 0;
}

#include "cooling.inc"

static int apply_vote(struct cooling_vote *v, bool on)
{
	return hot ? hot_apply(v, on) : pause_apply(v, on);
}

static void run_vote(struct cooling_vote *v, bool on)
{
	unsigned long state;

	device.devdata = v;
	assert(!cooling_set(&device, on));
	assert(v->update.queued);
	v->update.queued = false;
	cooling_update(&v->update);
	assert(!cooling_get(&device, &state) && state == v->applied);
}

static void pause_cases(void)
{
	struct cooling_vote v[18] = {0};
	unsigned int old = 0, target, i, j;

	first = v;
	count = 18;
	for (i = 0; i < 16; i++)
		v[i].mask = 1u << (i % 8);
	v[16].mask = 0x1c;
	v[17].mask = 0xe0;
	/* Walk every vote combination in Gray code order, then close the cycle. */
	for (i = 1; i <= (1u << 18); i++) {
		unsigned int next = i == (1u << 18) ? 0 : (i ^ (i >> 1));
		int changed = __builtin_ctz(old ^ next);

		assert(!pause_apply(&v[changed], !!(next & (1u << changed))));
		target = 0;
		for (j = 0; j < 18; j++)
			if (next & (1u << j))
				target |= v[j].mask;
		assert(target == paused && paused == hardware && notified == paused);
		old = next;
	}
	assert(!paused);
	reserved = 0x10;
	attempts = 0;
	assert(pause_apply(&v[16], true) == -EINVAL && !attempts && !paused);
	reserved = 0;
	failures = 6;
	run_vote(&v[16], true);
	assert(!paused && !v[16].applied && attempts == 6 && errors == 1 && sleeps == 5);
	failures = 2;
	run_vote(&v[16], true);
	assert(paused == 0x1c && attempts == 9 && sleeps == 7);
	run_vote(&v[2], true);
	assert(attempts == 9);
	failures = 1;
	assert(pause_apply(&v[16], false) == -EAGAIN && paused == 0x1c && v[16].applied);
	run_vote(&v[16], false);
	assert(paused == 4 && hardware == 4);
	run_vote(&v[2], false);
	run_vote(&v[2], true);
	run_vote(&v[16], true);
	run_vote(&v[2], false);
	assert(paused == 0x1c && hardware == 0x1c);
	run_vote(&v[16], false);
	assert(!paused && !notified);
	first = NULL;
	puts("PASS: 262144 pause combinations, shared masks, WALT mutation, retries and release");
}

static void hot_cases(void)
{
	struct cooling_vote v = { .mask = 8 };
	unsigned long state;

	hot = true;
	first = &v;
	count = 1;
	online_state = 1;
	assert(!cooling_online(3) && v.registration.queued);
	cooling_register(&v.registration);
	assert(!registrations);
	online = 8;
	failures = 2;
	cooling_register(&v.registration);
	cooling_register(&v.registration);
	assert(registrations == 3 && v.cdev == &device);
	assert(!cooling_max(&device, &state) && state == 1);
	assert(cooling_set(&device, 2) == -EINVAL);
	online = 0;
	run_vote(&v, true);
	assert(!v.owned && v.applied && cooling_online(3) == -EBUSY);
	run_vote(&v, false);
	assert(!online && !added && !v.applied);
	online = 8;
	failures = 6;
	run_vote(&v, true);
	assert(!v.owned && !v.applied && online && !cooling_online(3));
	race = true;
	run_vote(&v, true);
	assert(v.owned && v.applied && !online && removed == 9);
	failures = 1;
	assert(hot_apply(&v, false) == -EBUSY && v.owned && v.applied);
	run_vote(&v, false);
	assert(online == 8 && !v.owned && !v.applied && added == 2);
	assert(!cooling_set(&device, 1) && !cooling_set(&device, 0));
	cooling_update(&v.update);
	assert(online == 8 && removed == 9);
	run_vote(&v, true);
	assert(!online);
	cooling_shutdown();
	assert(online == 8 && !online_state && !release_failed && unregistered == 1 && deleted == 1);
	assert(!v.registration.queued && !v.update.queued && cooling_set(&device, 1) == -ENODEV);
	first = NULL;
	puts("PASS: registration, duplicate work, external offline, online veto, race, errors and shutdown");
}

static void shutdown_cases(void)
{
	struct cooling_vote v[2] = {{ .mask = 4 }, { .mask = 0x1c }};

	first = v;
	count = 2;
	hot = stopping = false;
	deleted = 0;
	registrations = 0;
	online = 0xff;
	failures = 6;
	cooling_register(&v[0].registration);
	assert(!v[0].cdev && registrations == 6);
	run_vote(&v[0], true);
	run_vote(&v[1], true);
	failures = 1;
	cooling_shutdown();
	assert(!paused && !notified && !hardware && !release_failed && deleted == 2);
	stopping = false;
	run_vote(&v[0], true);
	failures = 6;
	cooling_shutdown();
	assert(release_failed && hardware == 4 && paused == 4 && notified == 4);
	first = NULL;
	puts("PASS: registration exhaustion, overlapping teardown, persistent release failure");
}

int main(void)
{
	pause_cases();
	hot_cases();
	shutdown_cases();
	return 0;
}
