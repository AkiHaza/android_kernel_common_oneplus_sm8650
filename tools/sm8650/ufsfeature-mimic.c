// SPDX-License-Identifier: GPL-2.0
/*
 * Samsung UFS feature queries. Keep the vendor event and retry policy.
 * The pinned ACK handles management commands, MCQ/SDB and error recovery.
 * Derived from the OnePlus SM8650 vendor/ufsfeature-mimic.c.
 */

#include "ufsfeature.h"
#include <ufs/ufshcd.h>
#include "../core/ufshcd-priv.h"
#define CREATE_TRACE_POINTS
#include "ufsfeature-trace.h"

/* Query request retries */
#define QUERY_REQ_RETRIES 3
/* Query request timeout */
#define QUERY_REQ_TIMEOUT 1500 /* 1.5 seconds */

static void ufsf_add_query_upiu_trace(struct ufs_hba *hba,
				      enum ufs_trace_str_t str_t,
				      struct utp_upiu_req *rq_rsp)
{
	if (!trace_ufsfeature_upiu_enabled())
		return;

	trace_ufsfeature_upiu(dev_name(hba->dev), str_t, &rq_rsp->header,
			  &rq_rsp->qr, UFS_TSF_OSF);
}

int ufsf_query_flag_retry(struct ufs_hba *hba, enum query_opcode opcode,
			  enum flag_idn idn, u8 index, u8 selector,
			  bool *flag_res)
{
	int ret;
	int retries;

	for (retries = 0; retries < QUERY_REQ_RETRIES; retries++) {
		ret = ufshcd_query_flag_ext(hba, opcode, idn, index, selector,
					    QUERY_REQ_TIMEOUT, flag_res,
					    ufsf_add_query_upiu_trace);
		if (ret)
			dev_dbg(hba->dev,
				"%s: failed with error %d, retries %d\n",
				__func__, ret, retries);
		else
			break;
	}

	if (ret)
		dev_err(hba->dev,
			"%s: query flag, opcode %d, idn %d, failed with error %d after %d retries\n",
			__func__, opcode, idn, ret, retries);
	return ret;
}
