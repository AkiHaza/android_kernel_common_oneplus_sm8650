// SPDX-License-Identifier: GPL-2.0-only
/* Host harness for the four actual vendor operations, with ACK mailbox sizing. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
#define GENMASK(h, l) ((UINT64_MAX >> (63 - (h))) & (UINT64_MAX << (l)))
#define cpu_to_le32(v) ((u32)(v))
#define pr_err(...) ((void)0)

struct scmi_xfer {
	struct { void *buf; size_t len; } tx, rx;
};
struct scmi_protocol_handle;
struct scmi_xfer_ops {
	int (*xfer_get_init)(const struct scmi_protocol_handle *, u8, size_t, size_t, struct scmi_xfer **);
	int (*do_xfer)(const struct scmi_protocol_handle *, struct scmi_xfer *);
	void (*xfer_put)(const struct scmi_protocol_handle *, struct scmi_xfer *);
};
struct scmi_protocol_handle { const struct scmi_xfer_ops *xops; };
#include "vendor-ops.h"

static u32 payload[32], answer[32];
static struct scmi_xfer msg;
static u8 expected;
static int error;
static bool busy;
static size_t capacity = 104, response, calls, releases;

static int init(const struct scmi_protocol_handle *ph, u8 id, size_t tx, size_t rx,
		struct scmi_xfer **slot)
{
	assert(ph && id == expected && !busy);
	if (tx > capacity || rx > capacity)
		return -ERANGE;
	busy = true;
	*slot = &msg;
	msg.tx.buf = payload;
	msg.tx.len = tx;
	msg.rx.buf = answer;
	msg.rx.len = rx ? rx : capacity;
	return 0;
}

static int send(const struct scmi_protocol_handle *ph, struct scmi_xfer *t)
{
	assert(ph && t == &msg && busy && t->rx.len == capacity);
	assert(payload[0] == 0 && payload[1] == 0x554d4150 && payload[2] == 0x504d);
	assert(payload[3] == 11 && response <= t->rx.len);
	t->rx.len = response;
	calls++;
	return error;
}

static void put(const struct scmi_protocol_handle *ph, struct scmi_xfer *t)
{
	assert(ph && t == &msg && busy);
	busy = false;
	releases++;
}

int main(void)
{
	const struct scmi_xfer_ops ops = { init, send, put };
	const struct scmi_protocol_handle ph = { &ops };
	const u64 algo = 0x504d554d4150ULL;
	u32 buf[32] = { 0xa5 };
	struct scmi_xfer *slot;

	expected = SET_PARAM;
	assert(init(&ph, expected, 88, 128, &slot) == -ERANGE);
	assert(qcom_scmi_set_param(&ph, buf, algo, 11, 72) == 0);
	assert(msg.tx.len == 88 && !memcmp(payload + 4, buf, 72));
	assert(!qcom_scmi_set_param(&ph, buf, algo, 11, 88));
	assert(qcom_scmi_set_param(&ph, buf, algo, 11, 89) == -ERANGE);
	assert(qcom_scmi_set_param(&ph, buf, algo, 11, SIZE_MAX) == -ERANGE);
	assert(qcom_scmi_set_param(&ph, NULL, algo, 11, 1) == -EINVAL);
	expected = GET_PARAM;
	response = 8;
	answer[0] = 123;
	assert(qcom_scmi_get_param(&ph, buf, algo, 11, 4, 4) == -EMSGSIZE);
	assert(buf[0] == 0xa5 && !busy);
	error = -ETIMEDOUT;
	assert(qcom_scmi_get_param(&ph, buf, algo, 11, 4, 8) == -ETIMEDOUT);
	assert(buf[0] == 0xa5 && !busy);
	error = 0;
	assert(!qcom_scmi_get_param(&ph, buf, algo, 11, 4, 8));
	assert(buf[0] == 123);
	expected = START_ACTIVITY;
	assert(!qcom_scmi_start_activity(&ph, NULL, algo, 11, 0));
	expected = STOP_ACTIVITY;
	assert(!qcom_scmi_stop_activity(&ph, buf, algo, 11, 4));
	capacity = 128;
	expected = SET_PARAM;
	assert(!qcom_scmi_set_param(&ph, buf, algo, 11, 112));
	assert(calls == 8 && calls == releases && !busy);
	puts("SCMI mailbox: PMU frame, four commands, 104/128 limits, error paths and releases OK.");
	return 0;
}
