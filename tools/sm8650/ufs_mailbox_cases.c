// SPDX-License-Identifier: GPL-2.0-only
/* Synthetic mailbox buffers only. No firmware operations. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
#define __packed __attribute__((packed))
#include "mailbox_size.inc"

struct qmp_pkt { unsigned int size; void *data; };
struct mbox_client { struct tmecom *dev; };
struct tmecom {
	struct qmp_pkt pkt;
	void *txbuf;
	u8 rxbuf[MBOX_MAX_MSG_LEN];
	size_t rxsize;
	bool rx_done;
	int lock;
};
static struct tmecom *tmedev;
static int tmecom_lock, send_result, response_bytes, wait_result, sends;
static u8 txbuf[MBOX_MAX_MSG_LEN];
static int deliver(struct qmp_pkt *p);
#define dev_get_drvdata(d) (d)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))
#define mutex_lock(l) do { assert(!*(l)); *(l) = 1; } while (0)
#define mutex_unlock(l) do { assert(*(l)); *(l) = 0; } while (0)
static void drop(int **l) { mutex_unlock(*l); }
#define guard(type) LOCK
#define LOCK(l) int *held __attribute__((cleanup(drop))) = (l); mutex_lock(held)
#define memzero_explicit(p, n) memset(p, 0, n)
#define pr_err(...) ((void)0)
#define dev_err(...) ((void)0)
#define dev_info(...) ((void)0)
#define pr_debug(...) ((void)0)
#define wake_up_interruptible(q) ((void)0)
#define mbox_send_message(c, p) deliver(p)
#define wait_event_interruptible_timeout(q, ready, t) ((ready) ? 1 : wait_result)
#include "mailbox.inc"

static int deliver(struct qmp_pkt *p)
{
	struct mbox_client cl = { tmedev };
	u8 data[MBOX_MAX_MSG_LEN + 1];
	struct qmp_pkt pkt = {response_bytes, data};

	assert(tmecom_lock && tmedev->lock && p->data == txbuf);
	assert(!(p->size % 4) && p->size <= sizeof(txbuf));
	++sends;
	if (send_result < 0 || response_bytes < 0)
		return send_result;
	memset(data, 0x37, sizeof(data));
	tmecom_receive_message(&cl, &pkt);
	memset(data, 0, sizeof(data));
	return 0;
}

static void exercise(size_t request, size_t limit, int expected)
{
	u8 src[MBOX_MAX_MSG_LEN] = {1};
	u8 dst[MBOX_MAX_MSG_LEN + 1] = {};
	size_t n = limit;

	assert(tmecom_process_request(src, request, dst, &n) == expected);
	assert(!tmecom_lock && (!tmedev || !tmedev->lock));
	if (!expected) {
		assert(n == response_bytes - TMECOM_RX_HDR_SIZE && n <= limit);
		for (size_t i = 0; i < n; ++i)
			assert(dst[i] == 0x37);
		assert(!dst[n]);
	} else {
		assert(n == limit && !dst[0]);
	}
	for (size_t i = 0; i < sizeof(txbuf); ++i)
		assert(!txbuf[i]);
}

int main(void)
{
	struct tmecom dev = {.txbuf = txbuf};
	size_t max = MBOX_MAX_MSG_LEN - TMECOM_TX_HDR_SIZE;

	exercise(1, 4, -ENODEV);
	tmedev = &dev;
	exercise(0, 4, -EINVAL);
	exercise(max + 1, 4, -EINVAL);
	exercise(max, 0, -EINVAL);
	assert(!sends);
	send_result = -EBUSY;
	exercise(max, 4, -EAGAIN);
	send_result = 0;
	response_bytes = -1;
	exercise(1, 4, -ETIMEDOUT);
	wait_result = -EINTR;
	exercise(1, 4, -EINTR);
	wait_result = 0;
	for (response_bytes = 0; response_bytes <= MBOX_MAX_MSG_LEN + 1; ++response_bytes) {
		size_t n = (size_t)response_bytes;
		exercise(max, 13, n > TMECOM_RX_HDR_SIZE && n <= TMECOM_RX_HDR_SIZE + 13 ? 0 : -EPROTO);
	}
	response_bytes = MBOX_MAX_MSG_LEN;
	exercise(7, MBOX_MAX_MSG_LEN, 0);
	puts("Synthetic QMP lengths, mailbox ownership, timeouts and interruption passed");
	return 0;
}
