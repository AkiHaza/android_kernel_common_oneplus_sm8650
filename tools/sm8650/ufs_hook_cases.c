// SPDX-License-Identifier: GPL-2.0-only
/* Simulate the host boundary. No block device, kernel module or real I/O. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef int blk_status_t;
struct scsi_device { void *host; };
struct ufs_hba { void *host; };
struct scsi_cmnd { int cmd_len, allowed, result; unsigned resid; u8 cmnd[16]; };
struct request { int timeout, rq_flags; struct scsi_cmnd cmd; };
struct cq_entry { int unused; };
struct upiu { struct { int lun, transaction_code, status; } header; };
struct ufshcd_lrb {
	struct scsi_cmnd *cmd;
	struct upiu *ucd_req_ptr, *ucd_rsp_ptr;
	int lun;
};
struct ufsf_feature {
	struct ufs_hba *hba;
	struct scsi_device *sdev_ufs_lu[8];
	struct request *ctx_req;
	bool active, hooks_registered;
};

static struct ufsf_feature feature;
static struct request request;
static int lock, refs, status, fail_step, events, callbacks, barrier, cancelled;
static int prepares, updates, ccd, cmd_error;
static unsigned resid;
static bool no_request;
static int map_err;
#define WRITE_ONCE(a, b) ((a) = (b))
#define READ_ONCE(a) (a)
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))
#define SAM_STAT_GOOD 0
#define UPIU_TRANSACTION_RESPONSE 0x21
#define ufs_qcom_get_ufsf(h) (&feature)
#define ufsf_upiu_check_for_ccd(l) (ccd++)
#define ufsf_slave_configure(f, s) (updates++)
#define ufsf_prep_fn(f, l) (prepares++, 0)
#define ufsf_get_scsi_device(h, s) (refs++, 0)
#define scsi_device_put(s) (refs--)
#define mutex_lock(p) assert(lock++ == 0)
#define mutex_unlock(p) assert(--lock == 0)
#define scsi_alloc_request(q, op, flags) (no_request ? NULL : &request)
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENOMEM)
#define blk_rq_map_kern(r, b, l, flags) (map_err)
#define blk_mq_rq_to_pdu(r) (&(r)->cmd)
#define blk_mq_free_request(r) assert(!feature.ctx_req && lock)
#define COMMAND_SIZE(op) 10
#define RQF_QUIET 1
#define msecs_to_jiffies(ms) (ms)
#define blk_status_to_errno(s) (s)
#define scsi_get_resid(c) ((c)->resid)
#define tracepoint_synchronize_unregister() do { assert(!callbacks); barrier++; } while (0)
#define cancel_work_sync(w) do { assert(barrier && !callbacks); cancelled++; } while (0)
#define register_trace_android_vh_ufs_prepare_command(fn, f) install(1)
#define register_trace_android_vh_ufs_transfer_rsp_status(fn, f) install(2)
#define register_trace_android_vh_ufs_update_sdev(fn, f) install(3)
#define unregister_trace_android_vh_ufs_prepare_command(fn, f) uninstall(1)
#define unregister_trace_android_vh_ufs_transfer_rsp_status(fn, f) uninstall(2)
#define unregister_trace_android_vh_ufs_update_sdev(fn, f) uninstall(3)

static int install(int step)
{
	assert(++events == step);
	if (step == fail_step)
		return -EIO;
	callbacks++;
	return 0;
}

static void uninstall(int step)
{
	assert(callbacks-- == step);
}

uint32_t get_unaligned_be32(const u8 *p)
{
	uint32_t n;

	memcpy(&n, p, sizeof(n));
	return be32toh(n);
}

static int blk_execute_rq(struct request *rq, bool head);
#include "hooks.inc"

static int blk_execute_rq(struct request *rq, bool head)
{
	struct ufs_hba other = { 0 };
	struct request unrelated = { 0 };
	struct upiu req = { 0 }, rsp = { 0 };
	struct ufshcd_lrb l = { &rq->cmd, &req, &rsp, 0 };
	struct cq_entry cq = { 0 };
	int err = -EBUSY;

	assert(head && rq == feature.ctx_req && lock && refs == 1);
	assert(rq->timeout == 30000 && rq->cmd.allowed == 3 && rq->cmd.cmd_len == 10);
	ufsf_prepare_command(&feature, feature.hba, rq, &l, &err);
	assert(err == -EBUSY && !l.lun);
	err = 0;
	ufsf_prepare_command(&feature, &other, rq, &l, &err);
	assert(!l.lun);
	ufsf_prepare_command(&feature, feature.hba, &unrelated, &l, &err);
	assert(!l.lun && !req.header.lun);
	rq->cmd.cmnd[0] = 0x2a;
	ufsf_prepare_command(&feature, feature.hba, rq, &l, &err);
	assert(!l.lun && !req.header.lun);
	rq->cmd.cmnd[0] = READ_10;
	ufsf_prepare_command(&feature, feature.hba, rq, &l, &err);
	assert(!err && l.lun == 0x7f && req.header.lun == l.lun);
	rsp.header.transaction_code = UPIU_TRANSACTION_RESPONSE;
	int before = ccd;
	ufsf_transfer_rsp_status(&feature, feature.hba, &l, &cq, -EIO);
	ufsf_transfer_rsp_status(&feature, &other, &l, NULL, 0);
	rsp.header.status = 2;
	ufsf_transfer_rsp_status(&feature, feature.hba, &l, NULL, 0);
	assert(ccd == before);
	rsp.header.status = SAM_STAT_GOOD;
	ufsf_transfer_rsp_status(&feature, feature.hba, &l, NULL, 0);
	ufsf_transfer_rsp_status(&feature, feature.hba, &l, &cq, 0);
	assert(ccd == before + 2);
	rq->cmd.result = cmd_error;
	rq->cmd.resid = resid;
	return status;
}

int main(void)
{
	struct ufs_hba hba = { .host = &hba };
	struct scsi_device sd = { .host = hba.host };
	u8 cdb[10] = { READ_10, 0x02, 0x48, 0x50, 0x42, 0x30, 0, 0, 1, 0 };
	u8 buf[4096];

	for (fail_step = 1; fail_step <= 3; fail_step++) {
		events = barrier = 0;
		assert(ufsf_register_hooks(&hba) == -EIO);
		assert(!callbacks && !feature.hooks_registered && barrier == (fail_step > 1));
	}
	events = barrier = 0;
	assert(!ufsf_register_hooks(&hba) && callbacks == 3 && feature.hooks_registered);
	ufsf_update_sdev(&feature, &sd);
	assert(!updates);
	feature.active = true;
	ufsf_update_sdev(&feature, &sd);
	sd.host = &feature;
	ufsf_update_sdev(&feature, &sd);
	assert(updates == 1);
	sd.host = hba.host;
	feature.sdev_ufs_lu[0] = &sd;
#define EXEC(lun, len) ufsf_execute_dev_ctx_req(&feature, lun, cdb, buf, len)
	assert(EXEC(-1, 4096) == -EINVAL && EXEC(8, 4096) == -EINVAL);
	assert(EXEC(1, 4096) == -ENODEV && EXEC(0, 4097) == -EINVAL);
	no_request = true;
	assert(EXEC(0, 4096) == -ENOMEM && !refs && !lock);
	no_request = false;
	map_err = -ENOMEM;
	assert(EXEC(0, 4096) == -ENOMEM && !refs && !lock);
	map_err = 0;
	status = -ETIMEDOUT;
	assert(EXEC(0, 4096) == -ETIMEDOUT && !refs && !lock);
	status = 0;
	cmd_error = 2;
	assert(EXEC(0, 4096) == -EIO);
	cmd_error = 0;
	resid = 4097;
	assert(EXEC(0, 4096) == -EIO);
	resid = 2;
	memset(buf, 1, sizeof(buf));
	assert(!EXEC(0, 4096) && buf[4093] == 1 && !buf[4094] && !buf[4095]);
	assert(!feature.ctx_req && !lock && !refs && prepares == 12);
	ufsf_unregister_hooks(&hba);
	ufsf_unregister_hooks(&hba);
	assert(!feature.active && !callbacks && !feature.hooks_registered);
	assert(cancelled == 3 && barrier == 1);
	puts("PASS: UFS hook rollback, per-host isolation, LUN, MCQ/SDB and request lifetime (simulation)");
	return 0;
}
