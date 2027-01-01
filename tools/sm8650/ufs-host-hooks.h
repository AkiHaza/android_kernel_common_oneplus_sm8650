/* SPDX-License-Identifier: GPL-2.0-only */
/* Each callback filters on its own hba before reading the variant. */
static void ufs_qcom_unregister_hooks(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);

	if (!host->host_hooks_registered)
		return;
	host->host_hooks_registered = false;
	unregister_trace_android_vh_ufs_update_sdev(ufs_qcom_update_sdev, hba);
	unregister_trace_android_vh_ufs_check_int_errors(ufs_qcom_hook_check_int_errors, hba);
	unregister_trace_android_vh_ufs_send_uic_command(ufs_qcom_hook_send_uic_command, hba);
	unregister_trace_android_vh_ufs_compl_command(ufs_qcom_hook_compl_command, hba);
	unregister_trace_android_vh_ufs_send_command(ufs_qcom_hook_send_command, hba);
	tracepoint_synchronize_unregister();
}

static int ufs_qcom_register_hooks(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);
	int err;

	err = register_trace_android_vh_ufs_send_command(ufs_qcom_hook_send_command, hba);
	if (err)
		return err;
	err = register_trace_android_vh_ufs_compl_command(ufs_qcom_hook_compl_command, hba);
	if (err)
		goto send;
	err = register_trace_android_vh_ufs_send_uic_command(ufs_qcom_hook_send_uic_command, hba);
	if (err)
		goto complete;
	err = register_trace_android_vh_ufs_check_int_errors(ufs_qcom_hook_check_int_errors, hba);
	if (err)
		goto uic;
	err = register_trace_android_vh_ufs_update_sdev(ufs_qcom_update_sdev, hba);
	if (err)
		goto errors;
	host->host_hooks_registered = true;
	return 0;

errors:
	unregister_trace_android_vh_ufs_check_int_errors(ufs_qcom_hook_check_int_errors, hba);
uic:
	unregister_trace_android_vh_ufs_send_uic_command(ufs_qcom_hook_send_uic_command, hba);
complete:
	unregister_trace_android_vh_ufs_compl_command(ufs_qcom_hook_compl_command, hba);
send:
	unregister_trace_android_vh_ufs_send_command(ufs_qcom_hook_send_command, hba);
	tracepoint_synchronize_unregister();
	return err;
}
