// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2023 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Adapted from OnePlusOSS/android_kernel_oneplus_sm8650,
 * b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb, drivers/soc/qcom/.
 */

#include <linux/firmware/qcom/qcom_scm.h>
#include <linux/gunyah/gh_rm_drv.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/gh_cpusys_vm_mem_access.h>
#include <linux/slab.h>
#include <soc/qcom/secure_buffer.h>

struct gh_cpusys_vm_data {
	struct device *dev;
	struct resource res;
	u32 label;
	u32 peer_name;
	struct notifier_block rm_nb;
	gh_memparcel_handle_t memparcel;
	bool mem_shared;
};

/* The HW fence client queries a single Pineapple shared buffer. */
static DEFINE_MUTEX(cpusys_lock);
static struct gh_cpusys_vm_data *cpusys;

int gh_cpusys_vm_get_share_mem_info(struct resource *res)
{
	int ret = 0;

	mutex_lock(&cpusys_lock);
	if (!res || !cpusys)
		ret = -EINVAL;
	else if (!cpusys->mem_shared)
		ret = -ENXIO;
	else
		*res = cpusys->res;
	mutex_unlock(&cpusys_lock);
	return ret;
}
EXPORT_SYMBOL(gh_cpusys_vm_get_share_mem_info);

static int gh_cpusys_vm_share_mem(struct gh_cpusys_vm_data *data,
				  gh_vmid_t self, gh_vmid_t peer)
{
	struct qcom_scm_vmperm src[] = {
		{self, PERM_READ | PERM_WRITE | PERM_EXEC},
	};
	struct qcom_scm_vmperm dst[] = {
		{self, PERM_READ | PERM_WRITE},
		{peer, PERM_READ | PERM_WRITE},
	};
	struct gh_acl_desc *acl;
	struct gh_sgl_desc *sgl;
	struct resource *res = &data->res;
	u64 owners, shared;
	int ret, rollback;

	if (self >= 64 || peer >= 64 || self == peer)
		return -EINVAL;
	owners = BIT_ULL(self);
	shared = owners | BIT_ULL(peer);

	/* Never leave an assigned region behind on descriptor allocation failure. */
	acl = kzalloc(struct_size(acl, acl_entries, 2), GFP_KERNEL);
	if (!acl)
		return -ENOMEM;
	sgl = kzalloc(struct_size(sgl, sgl_entries, 1), GFP_KERNEL);
	if (!sgl) {
		kfree(acl);
		return -ENOMEM;
	}
	acl->n_acl_entries = 2;
	acl->acl_entries[0].vmid = self;
	acl->acl_entries[0].perms = GH_RM_ACL_R | GH_RM_ACL_W;
	acl->acl_entries[1].vmid = peer;
	acl->acl_entries[1].perms = GH_RM_ACL_R | GH_RM_ACL_W;
	sgl->n_sgl_entries = 1;
	sgl->sgl_entries[0].ipa_base = res->start;
	sgl->sgl_entries[0].size = resource_size(res);

	ret = qcom_scm_assign_mem(res->start, resource_size(res), &owners,
				  dst, ARRAY_SIZE(dst));
	if (ret)
		goto out;

	ret = ghd_rm_mem_share(GH_RM_MEM_TYPE_NORMAL, 0, data->label,
			       acl, sgl, NULL, &data->memparcel);
	if (ret) {
		rollback = qcom_scm_assign_mem(res->start, resource_size(res),
					       &shared, src, ARRAY_SIZE(src));
		if (rollback)
			dev_err(data->dev, "Failed to restore HLOS ownership: %d\n",
				rollback);
	}
out:
	kfree(acl);
	kfree(sgl);
	return ret;
}

static int gh_cpusys_vm_mem_rm_cb(struct notifier_block *nb, unsigned long cmd,
				  void *payload)
{
	struct gh_cpusys_vm_data *data = container_of(nb, struct gh_cpusys_vm_data, rm_nb);
	struct gh_rm_notif_vm_status_payload *status = payload;
	gh_vmid_t self, peer;
	int ret;

	if (cmd != GH_RM_NOTIF_VM_STATUS ||
	    (status->vm_status != GH_RM_VM_STATUS_READY &&
	     status->vm_status != GH_RM_VM_STATUS_RESET))
		return NOTIFY_DONE;
	if (ghd_rm_get_vmid(data->peer_name, &peer) || peer != status->vmid ||
	    ghd_rm_get_vmid(GH_PRIMARY_VM, &self))
		return NOTIFY_DONE;

	mutex_lock(&cpusys_lock);
	if (status->vm_status == GH_RM_VM_STATUS_RESET) {
		data->mem_shared = false;
	} else if (!data->mem_shared) {
		ret = gh_cpusys_vm_share_mem(data, self, peer);
		if (ret)
			dev_err(data->dev, "Failed to share CPUSYS memory: %d\n", ret);
		else
			data->mem_shared = true;
	}
	mutex_unlock(&cpusys_lock);
	return NOTIFY_DONE;
}

static int gh_cpusys_vm_mem_access_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np;
	struct gh_cpusys_vm_data *data;
	int ret;

	if (!qcom_scm_is_available())
		return -EPROBE_DEFER;

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	data->dev = dev;
	ret = of_property_read_u32(dev->of_node, "gunyah-label", &data->label);
	if (ret)
		return dev_err_probe(dev, ret, "Missing Gunyah label\n");
	ret = of_property_read_u32(dev->of_node, "peer-name", &data->peer_name);
	if (ret || data->peer_name != GH_CPUSYS_VM)
		return dev_err_probe(dev, -EINVAL, "Invalid CPUSYS peer\n");

	np = of_parse_phandle(dev->of_node, "shared-buffer", 0);
	if (!np)
		return dev_err_probe(dev, -EINVAL, "Missing shared buffer\n");
	ret = of_address_to_resource(np, 0, &data->res);
	of_node_put(np);
	if (ret)
		return dev_err_probe(dev, ret, "Invalid shared buffer\n");

	/* Register before the HW fence client so it can observe the result. */
	data->rm_nb.notifier_call = gh_cpusys_vm_mem_rm_cb;
	data->rm_nb.priority = INT_MAX;
	mutex_lock(&cpusys_lock);
	if (cpusys) {
		mutex_unlock(&cpusys_lock);
		return -EBUSY;
	}
	ret = gh_rm_register_notifier(&data->rm_nb);
	if (!ret)
		cpusys = data;
	mutex_unlock(&cpusys_lock);
	if (ret)
		return dev_err_probe(dev, ret, "Cannot register RM notifier\n");
	platform_set_drvdata(pdev, data);
	return 0;
}

static void gh_cpusys_vm_mem_access_remove(struct platform_device *pdev)
{
	struct gh_cpusys_vm_data *data = platform_get_drvdata(pdev);

	gh_rm_unregister_notifier(&data->rm_nb);
	mutex_lock(&cpusys_lock);
	cpusys = NULL;
	mutex_unlock(&cpusys_lock);
}

static const struct of_device_id gh_cpusys_vm_mem_access_of_match[] = {
	{ .compatible = "qcom,cpusys-vm-shmem-access" },
	{}
};
MODULE_DEVICE_TABLE(of, gh_cpusys_vm_mem_access_of_match);

static struct platform_driver gh_cpusys_vm_mem_access_driver = {
	.probe = gh_cpusys_vm_mem_access_probe,
	.remove = gh_cpusys_vm_mem_access_remove,
	.driver = {
		.name = "gh_cpusys_vm_mem_access",
		.of_match_table = gh_cpusys_vm_mem_access_of_match,
	},
};
module_platform_driver(gh_cpusys_vm_mem_access_driver);

MODULE_DESCRIPTION("Qualcomm CPUSYS VM Memory Access Driver");
MODULE_LICENSE("GPL");
