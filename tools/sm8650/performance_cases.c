// SPDX-License-Identifier: GPL-2.0-only
/* Share the transport and driver functions with the existing SCMI harness. */
#include <limits.h>
#include <stdlib.h>
#define main power_cases
#include "scmi_cases.c"
#undef main

typedef uint16_t u16;
typedef uint16_t __le16;
typedef uint32_t __le32;
#define cpu_to_le16(x) ((u16)(x))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define guard(type) (void)
#define WRITE_ONCE(dst, val) ((dst) = (val))
#define clamp(v, a, b) ((v) < (a) ? (a) : (v) > (b) ? (b) : (v))
#define strim(s) (s)
#define kstrndup(s, n, g) strndup(s, n)
#define __free(fn) __attribute__((cleanup(release_copy)))
static void release_copy(char **p) { free(*p); }

static int kstrtoint(const char *s, int base, int *value)
{
	char *end;
	long n = strtol(s, &end, base);

	if (!*s || *end || n < INT_MIN || n > INT_MAX)
		return -EINVAL;
	*value = n;
	return 0;
}
static int kstrtouint(const char *s, int base, unsigned int *out)
{
	int n;

	if (kstrtoint(s, base, &n) || n < 0)
		return -EINVAL;
	*out = n;
	return 0;
}
static int kstrtou16(const char *s, int base, u16 *out)
{
	unsigned int n;

	if (kstrtouint(s, base, &n) || n > UINT16_MAX)
		return -EINVAL;
	*out = n;
	return 0;
}

static struct scmi_protocol_handle *plh_handle;
static const struct {
	__typeof__(&qcom_scmi_set_param) set_param;
	__typeof__(&qcom_scmi_start_activity) start_activity;
	__typeof__(&qcom_scmi_stop_activity) stop_activity;
} vendor_ops = { qcom_scmi_set_param, qcom_scmi_start_activity, qcom_scmi_stop_activity },
  *plh_ops = &vendor_ops;
static int plh_lock, notify_lock;
struct notifier_block;
struct core_ctl_notif_data {
	unsigned int nr_big, coloc_load_pct, ta_util_pct[4], cur_cap_pct[4];
};
static unsigned int aggr_big_nr, aggr_top_load, top_load[3], curr_cap[3], notifications;
#define DECLARE_WORK(name, fn) int name
#define schedule_work(work) ((void)(work), notifications++)
#define NOTIFY_OK 1
#include "perf.inc"

static int send_plh(const struct scmi_protocol_handle *ph, struct scmi_xfer *t)
{
	assert(ph && t == &msg && busy && t->tx.len <= capacity);
	calls++;
	return error;
}

static ssize_t update(struct plh_state *s, bool launch, const char *str)
{
	return plh_update(s, launch, str, strlen(str), PLH_ACTIVITY_START);
}

static void tables(void)
{
	const struct scmi_xfer_ops ops = { init, send_plh, put };
	struct scmi_protocol_handle ph = { &ops };
	struct plh_state s = {}, l = {};
	const char *scroll = "Init:1:90,2,1500";
	const char *launch = "Init:2:0,1,300:3,2,800,4,1200";
	const u16 first[] = { 1, 1, 90, 2, 1500, 0 };
	const u16 second[] = { 2, 0, 1, 1, 300, 3, 2, 2, 800, 4, 1200, 0 };
	const char *invalid[] = { "Init:", "Init:0", "Init:1:0", "Init:1:0,2",
		"Init:2:1,2,3", "Init:1:0,2,65536", "Init:1:0,1,2:1,2,3", "Init:1:0,1,2,",
		"Init:1:0,1,2,3,4,5,6,7,8,9,10,11,12" };
	char full[512];

	assert(update(&s, false, scroll) == -ENODEV);
	plh_handle = &ph;
	assert(update(&s, false, "1") == -EINVAL);
	for (int i = 0; i < ARRAY_SIZE(invalid); i++) {
		assert(update(&s, false, invalid[i]) == -EINVAL);
		assert(update(&l, true, invalid[i]) == -EINVAL);
	}
	assert(update(&s, false, launch) == -EINVAL && !calls);
	expected = SET_PARAM;
	assert(update(&s, false, scroll) == strlen(scroll));
	assert(payload[1] == 0x414c474f && payload[2] == 0x53504c48 && payload[3] == 1);
	assert(msg.tx.len == 16 + sizeof(first) && !memcmp(payload + 4, first, sizeof(first)));
	assert(update(&l, true, launch) == strlen(launch));
	assert(payload[2] == 0x4c504c48 && msg.tx.len == 16 + sizeof(second));
	assert(!memcmp(payload + 4, second, sizeof(second)));
	assert(plh_update(&l, true, "31", 2, PLH_SET_SAMPLE_PERIOD_MS) == 2 && l.sample_ms == 30);
	assert(payload[4] == 30 && s.sample_ms == 0);
	error = -EIO;
	assert(plh_update(&l, true, "5", 1, PLH_SET_SAMPLE_PERIOD_MS) == -EIO && l.sample_ms == 30);
	error = 0;
	expected = START_ACTIVITY;
	assert(update(&s, false, "1") == 1 && payload[3] == 4 && s.notif == 1);
	expected = STOP_ACTIVITY;
	assert(update(&s, false, "0") == 1 && payload[3] == 5 && !s.notif);
	expected = SET_PARAM;
	for (int mode = 0; mode < 2; mode++) {
		struct plh_state state = {};
		int rows = mode ? 4 : 8;
		u16 words[PLH_MAX_WORDS + 1] = {};
		char copy[512];

		snprintf(full, sizeof(full), "Init:%d", rows);
		for (int i = 0; i < rows; i++)
			strcat(full, ":0,1,2,3,4,5,6,7,8,9,10");
		words[PLH_MAX_WORDS] = 123;
		assert(plh_encode(strcpy(copy, full), mode, words) == (mode ? 100 : 180));
		assert(words[PLH_MAX_WORDS] == 123);
		assert(update(&state, mode, full) == -ERANGE && !state.initialized);
	}
	assert(!busy && releases == calls);
	plh_handle = NULL;
}

int main(void)
{
	struct core_ctl_notif_data d = { 2, 80, { 45, 20, 50, 99 }, { 23, 25, 52, 77 } };

	tables();
	for (int i = 0; i < POLL_INT * 2; i++) {
		d.nr_big = i % POLL_INT ? 2 : 3;
		assert(msm_perf_core_ctl_notify(NULL, 0, &d) == NOTIFY_OK);
		assert(notifications == (i + 1) / POLL_INT);
	}
	assert(aggr_big_nr == 3 && aggr_top_load == 80);
	assert(!memcmp(d.ta_util_pct, top_load, sizeof(top_load)));
	assert(!memcmp(d.cur_cap_pct, curr_cap, sizeof(curr_cap)));
	puts("PASS: WALT aggregation, scroll/launch PLH encoding, SCMI errors, padding and mailbox limits (host)");
	return 0;
}
