/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the candidate ufsfeature.c, after the feature definitions. */
#include <trace/hooks/ufshcd.h>

static void ufsf_prepare_command(void *data, struct ufs_hba *hba, struct request *rq,
				 struct ufshcd_lrb *lrbp, int *err)
{
	struct ufsf_feature *ufsf = data;

	if (ufsf->hba != hba || !smp_load_acquire(&ufsf->active) || *err || !lrbp->cmd)
		return;
	if (rq && rq == READ_ONCE(ufsf->ctx_req))
		ufsf_change_lun(ufsf, lrbp);
	*err = ufsf_prep_fn(ufsf, lrbp);
}

/* ACK has now interpreted the correct OCS source for both MCQ and SDB. */
static void ufsf_transfer_rsp_status(void *data, struct ufs_hba *hba,
				     struct ufshcd_lrb *lrbp, struct cq_entry *cqe, int result)
{
	struct ufsf_feature *ufsf = data;

	if (ufsf->hba != hba || !smp_load_acquire(&ufsf->active) || result || !lrbp->cmd)
		return;
	if (lrbp->ucd_rsp_ptr->header.transaction_code != UPIU_TRANSACTION_RESPONSE ||
	    lrbp->ucd_rsp_ptr->header.status != SAM_STAT_GOOD)
		return;
	ufsf_upiu_check_for_ccd(lrbp);
}

static void ufsf_update_sdev(void *data, struct scsi_device *sdev)
{
	struct ufsf_feature *ufsf = data;

	if (sdev->host == ufsf->hba->host && smp_load_acquire(&ufsf->active))
		ufsf_slave_configure(ufsf, sdev);
}

int ufsf_register_hooks(struct ufs_hba *hba)
{
	struct ufsf_feature *ufsf = ufs_qcom_get_ufsf(hba);
	int ret;

	/* Register while the variant can still propagate errors to probe. */
	ufsf->hba = hba;
	ret = register_trace_android_vh_ufs_prepare_command(ufsf_prepare_command, ufsf);
	if (ret)
		return ret;
	ret = register_trace_android_vh_ufs_transfer_rsp_status(ufsf_transfer_rsp_status, ufsf);
	if (ret)
		goto undo_prepare;
	ret = register_trace_android_vh_ufs_update_sdev(ufsf_update_sdev, ufsf);
	if (ret)
		goto undo_status;
	ufsf->hooks_registered = true;
	return 0;

undo_status:
	unregister_trace_android_vh_ufs_transfer_rsp_status(ufsf_transfer_rsp_status, ufsf);
undo_prepare:
	unregister_trace_android_vh_ufs_prepare_command(ufsf_prepare_command, ufsf);
	tracepoint_synchronize_unregister();
	return ret;
}

void ufsf_unregister_hooks(struct ufs_hba *hba)
{
	struct ufsf_feature *ufsf = ufs_qcom_get_ufsf(hba);
	bool active;

	if (!ufsf->hooks_registered)
		return;
	active = READ_ONCE(ufsf->active);
	smp_store_release(&ufsf->active, false);
	unregister_trace_android_vh_ufs_update_sdev(ufsf_update_sdev, ufsf);
	unregister_trace_android_vh_ufs_transfer_rsp_status(ufsf_transfer_rsp_status, ufsf);
	unregister_trace_android_vh_ufs_prepare_command(ufsf_prepare_command, ufsf);
	tracepoint_synchronize_unregister();
	ufsf->hooks_registered = false;
	if (active) {
		cancel_work_sync(&ufsf->device_check_work);
		cancel_work_sync(&ufsf->reset_wait_work);
		cancel_work_sync(&ufsf->resume_work);
	}
}
