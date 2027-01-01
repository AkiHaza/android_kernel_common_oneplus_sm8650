// SPDX-License-Identifier: GPL-2.0-only
/* Host-only test doubles. Nothing in this file is built into a kernel or module. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
enum query_opcode {
	UPIU_QUERY_OPCODE_READ_FLAG = 5, UPIU_QUERY_OPCODE_SET_FLAG,
	UPIU_QUERY_OPCODE_CLEAR_FLAG, UPIU_QUERY_OPCODE_TOGGLE_FLAG,
};
enum flag_idn { TEST_FLAG = 0x0e };
enum dev_cmd_type { DEV_CMD_TYPE_QUERY };
enum ufs_trace_str_t { UFS_QUERY_SEND, UFS_QUERY_COMP, UFS_QUERY_ERR };
enum { UPIU_QUERY_FUNC_STANDARD_READ_REQUEST = 1, UPIU_QUERY_FUNC_STANDARD_WRITE_REQUEST = 0x81 };
struct utp_upiu_req { u8 opcode, idn, index, selector; };
struct ufs_query_req { u8 query_func; struct utp_upiu_req upiu_req; };
struct ufs_query_res { struct { u32 value; } upiu_res; };
struct ufshcd_lrb { struct utp_upiu_req *ucd_req_ptr, *ucd_rsp_ptr; };
struct ufs_hba {
	u32 reserved_slot;
	struct ufshcd_lrb lrb[1];
	struct {
		struct { struct ufs_query_req request; struct ufs_query_res response; } query;
	} dev_cmd;
};
typedef void (*ufshcd_query_trace_fn)(struct ufs_hba *, enum ufs_trace_str_t,
				      struct utp_upiu_req *);

#define BUG_ON(x) assert(!(x))
#define unlikely(x) (x)
#define dev_dbg(...) ((void)0)
#define dev_err(...) ((void)0)
#define be32_to_cpu(x) be32toh(x)
#define lockdep_assert_held(x) assert(locked)
#define ufshcd_dev_man_lock(h) do { assert(!locked); locked = true; } while (0)
#define ufshcd_dev_man_unlock(h) do { assert(locked); locked = false; } while (0)

static struct utp_upiu_req rsp;
static bool locked;
static int compose_error, fail_count, attempts, sends, completions, errors;
static int expected_selector, expected_opcode, expected_timeout, dev_cmd_timeout = 731;

static int ufshcd_compose_dev_cmd(struct ufs_hba *h, struct ufshcd_lrb *l,
				  enum dev_cmd_type type, u32 tag)
{
	struct ufs_query_req *q = &h->dev_cmd.query.request;

	assert(locked && type == DEV_CMD_TYPE_QUERY && tag == 0);
	assert(q->upiu_req.selector == expected_selector && q->upiu_req.index == 2);
	assert(q->upiu_req.opcode == expected_opcode && q->upiu_req.idn == TEST_FLAG);
	assert(q->query_func == (expected_opcode == UPIU_QUERY_OPCODE_READ_FLAG ? 1 : 0x81));
	l->ucd_req_ptr = &q->upiu_req;
	l->ucd_rsp_ptr = &rsp;
	return compose_error;
}

static int ufshcd_issue_dev_cmd(struct ufs_hba *h, struct ufshcd_lrb *l, u32 tag, int timeout)
{
	assert(locked && timeout == expected_timeout && tag == 0 && l == h->lrb);
	attempts++;
	if (attempts <= fail_count)
		return -ETIMEDOUT;
	h->dev_cmd.query.response.upiu_res.value = htobe32(0x101);
	return 0;
}

static void ufsf_add_query_upiu_trace(struct ufs_hba *h, enum ufs_trace_str_t type,
				      struct utp_upiu_req *upiu)
{
	assert(locked);
	if (type == UFS_QUERY_SEND) {
		assert(upiu == &h->dev_cmd.query.request.upiu_req);
		assert(attempts == sends);
		sends++;
	} else {
		assert(upiu == &rsp && attempts == sends);
		if (type == UFS_QUERY_ERR)
			errors++;
		else
			completions++;
	}
}

struct ufsf_feature { struct ufs_hba *hba; };
struct ufshid_dev {
	struct ufsf_feature *ufsf;
	bool hid_trigger, manual_ahit_disable, manual_suspend_block, ahit_held;
};
static int pm, holds, depth, pause_err, resume_err, query_err, cleanup_err, scheduled;
static bool paused, blocked, suspended, missing;
static unsigned timer, requested;
#define CONFIG_UFSHID_POC 1
#define __must_hold(x)
#define WARN_MSG(...) ((void)0)
#define ERR_MSG(...) ((void)0)
#define HID_SUSPEND 1
#define ufshid_get_state(f) suspended
#define pm_runtime_suspended(d) true
#define wait_for_completion_timeout(c, t) false
#define ufshid_is_not_present(h) missing
#define ufshcd_is_auto_hibern8_supported(h) true
#define ufshcd_hold(h) do { assert(pm); holds++; } while (0)
#define ufshcd_release(h) do { assert(holds > 0); holds--; } while (0)
#define USEC_PER_SEC 1000000
#define ufsf_resume_command_processing(h) do { assert(paused); paused = false; } while (0)
#define ufshcd_ahit_disable(h) do { assert(paused); depth++; } while (0)
#define ufshcd_ahit_enable(h) do { assert(depth > 0); if (!--depth) timer = requested; } while (0)
#define ufshcd_writel(h, v, r) do { assert(paused && depth); timer = (v); } while (0)
#define mb() ((void)0)
#define ufshid_init_lba_trigger_mode(h) ((void)0)
#define ufshid_block_enter_suspend(h) (blocked = true)
#define ufshid_allow_enter_suspend(h) (blocked = false)
#define ufshid_execute_query_op(h) (assert(blocked && pm && !paused && !timer), query_err)
#define ufshid_write_attr(h, idn, op) (assert(pm && blocked), cleanup_err)
#define ufshid_schedule_delayed_work(w, t) (scheduled++)

static int ufshcd_rpm_resume_and_get(struct ufs_hba *h)
{
	if (!resume_err)
		pm++;
	return resume_err;
}

static void ufsf_rpm_put_noidle(struct ufs_hba *h)
{
	assert(pm > 0);
	pm--;
}

static int ufsf_pause_command_processing(struct ufs_hba *h, int timeout)
{
	assert(!paused && holds && timeout == USEC_PER_SEC);
	paused = !pause_err;
	return pause_err;
}

#include "functions.inc"

static void test_flags(struct ufs_hba *h)
{
	bool flag = false;

	assert(UFSFEATURE_SELECTOR == 1 && QUERY_REQ_TIMEOUT == 1500 && QUERY_REQ_RETRIES == 3);
	expected_timeout = 1500;
	expected_selector = 1;
	expected_opcode = UPIU_QUERY_OPCODE_READ_FLAG;
	fail_count = 2;
	assert(!ufsf_query_flag_retry(h, expected_opcode, TEST_FLAG, 2, UFSFEATURE_SELECTOR, &flag));
	assert(flag && !locked && attempts == 3 && errors == 2 && sends == 3 && completions == 1);
	fail_count = 6;
	flag = false;
	assert(ufsf_query_flag_retry(h, expected_opcode, TEST_FLAG, 2, 1, &flag) == -ETIMEDOUT);
	assert(!flag && !locked && attempts == 6 && errors == 5 && sends == 6 && completions == 1);
	assert(ufshcd_query_flag_ext(h, expected_opcode, TEST_FLAG, 2, 1, 1500, NULL, NULL) == -EINVAL);
	assert(ufshcd_query_flag_ext(h, 0, TEST_FLAG, 2, 1, 1500, &flag, NULL) == -EINVAL);
	compose_error = -EIO;
	assert(ufsf_query_flag_retry(h, expected_opcode, TEST_FLAG, 2, 1, &flag) == -EIO);
	assert(attempts == 6 && !locked && sends == 6);
	compose_error = 0;
	for (expected_opcode = UPIU_QUERY_OPCODE_SET_FLAG;
	     expected_opcode <= UPIU_QUERY_OPCODE_TOGGLE_FLAG; expected_opcode++)
		assert(!ufsf_query_flag_retry(h, expected_opcode, TEST_FLAG, 2, 1, NULL));
	assert(sends == 9 && completions == 4 && !locked);
	expected_timeout = dev_cmd_timeout;
	expected_selector = 0;
	expected_opcode = UPIU_QUERY_OPCODE_READ_FLAG;
	assert(!ufshcd_query_flag(h, expected_opcode, TEST_FLAG, 2, &flag));
	assert(flag && attempts == 10 && sends == 9 && !locked);
}

static void test_hid(struct ufs_hba *h)
{
	struct ufsf_feature feature = { .hba = h };
	struct ufshid_dev hid = { .ufsf = &feature };

	timer = requested = 42;
	resume_err = -EIO;
	assert(ufshid_trigger_on(&hid) == -EIO && !pm);
	resume_err = 0;
	suspended = true;
	assert(ufshid_trigger_on(&hid) == -ETIMEDOUT && !pm);
	suspended = false;
	missing = true;
	assert(ufshid_trigger_on(&hid) == -ENODEV && !pm);
	missing = false;
	pause_err = -EBUSY;
	assert(ufshid_trigger_on(&hid) == -EBUSY && !pm && !depth && !holds && timer == 42);
	pause_err = 0;
	query_err = -EIO;
	assert(ufshid_trigger_on(&hid) == -EIO && !blocked && !pm && !depth && timer == 42);
	cleanup_err = -ENODEV;
	assert(ufshid_trigger_on(&hid) == -EIO && !hid.hid_trigger && !scheduled);
	query_err = cleanup_err = 0;
	assert(!ufshid_trigger_on(&hid) && !ufshid_trigger_on(&hid));
	assert(scheduled == 1 && blocked && !timer && depth == 1 && !pm && !holds);
	requested = 71;
	assert(!ufshid_trigger_off(&hid) && !ufshid_trigger_off(&hid));
	assert(!blocked && !depth && !pm && timer == 71);
	/* A pre-existing disabler and a manual HID request both survive rollback. */
	depth = 1;
	timer = 0;
	hid.manual_ahit_disable = hid.manual_suspend_block = true;
	pm++;
	assert(!ufshid_set_ahit_block(&hid, true));
	assert(!ufshid_trigger_on(&hid) && !ufshid_trigger_off(&hid));
	assert(depth == 2 && hid.ahit_held && blocked && pm == 1);
	assert(!ufshid_set_ahit_block(&hid, false));
	assert(!ufshid_set_ahit_block(&hid, false));
	assert(!timer && depth == 1 && !paused && !holds);
	ufsf_rpm_put_noidle(h);
}

int main(void)
{
	struct ufs_hba h = { 0 };

	test_flags(&h);
	test_hid(&h);
	puts("PASS: UFS flags, UPIU trace order, retries, PM, AHIT and trigger rollback (host simulation)");
	return 0;
}
