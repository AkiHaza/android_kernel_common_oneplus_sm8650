/* SPDX-License-Identifier: GPL-2.0-only */
/* Pineapple has split windows. Neither ICE window belongs to MCQ. */
#define QCOM_OPR_STRIDE 0x100
#define QCOM_OPR_SIZE 0x40

static bool ufs_qcom_window_fits(resource_size_t size, resource_size_t offset,
				 resource_size_t length)
{
	return length && !(offset % 4) && !(length % 4) &&
	       offset <= size && length <= size - offset;
}

static int ufs_qcom_mcq_config_resource(struct ufs_hba *hba)
{
	struct platform_device *pdev = to_platform_device(hba->dev);
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);
	struct resource *mem, *cfg, *sqd, *vs;
	resource_size_t cfg_bytes, delta;
	void __iomem *base;

	mem = platform_get_resource_byname(pdev, IORESOURCE_MEM, "ufs_mem");
	cfg = platform_get_resource_byname(pdev, IORESOURCE_MEM, "mcq");
	sqd = platform_get_resource_byname(pdev, IORESOURCE_MEM, "mcq_sqd");
	vs = platform_get_resource_byname(pdev, IORESOURCE_MEM, "mcq_vs");
	if (!mem || !sqd || !vs)
		return -ENODEV;

	/* The vendor CQ interrupt summary is a single 32-bit register. */
	if (!hba->nr_hw_queues || hba->nr_hw_queues > 32 ||
	    sqd->start < mem->start || sqd->start % 4 || vs->start % 4 ||
	    !ufs_qcom_window_fits(resource_size(sqd), 0,
				  hba->nr_hw_queues * QCOM_OPR_STRIDE) ||
	    !ufs_qcom_window_fits(resource_size(vs), UFS_MEM_CQIS_VS, sizeof(u32)))
		return -EINVAL;

	delta = sqd->start - mem->start;
	if (delta > U32_MAX - (hba->nr_hw_queues * QCOM_OPR_STRIDE - 1))
		return -ERANGE;

	cfg_bytes = hba->nr_hw_queues * MCQ_QCFG_SIZE;
	if (!cfg) {
		resource_size_t offset = MCQ_SQATTR_OFFSET(hba->mcq_capabilities);

		/* The original DT omits "mcq". Reserve exactly the advertised
		 * queue registers, with the same devres lifetime as the mappings.
		 */
		if (!offset || check_add_overflow(mem->start, offset, &host->mcq_cfg.start) ||
		    check_add_overflow(host->mcq_cfg.start, cfg_bytes - 1, &host->mcq_cfg.end))
			return -EINVAL;
		cfg = &host->mcq_cfg;
		cfg->name = "mcq";
		cfg->flags = IORESOURCE_MEM;
	}
	if (cfg->start % 4 || !ufs_qcom_window_fits(resource_size(cfg), 0, cfg_bytes))
		return -EINVAL;

	base = devm_ioremap_resource(hba->dev, cfg);
	if (IS_ERR(base))
		return PTR_ERR(base);
	host->mcq_sqd = devm_ioremap_resource(hba->dev, sqd);
	if (IS_ERR(host->mcq_sqd))
		return PTR_ERR(host->mcq_sqd);
	host->mcq_vs = devm_ioremap_resource(hba->dev, vs);
	if (IS_ERR(host->mcq_vs))
		return PTR_ERR(host->mcq_vs);

	host->mcq_delta = delta;
	host->mcq_cfg_bytes = cfg_bytes;
	host->mcq_sqd_bytes = resource_size(sqd);
	host->mcq_vs_bytes = resource_size(vs);
	hba->mcq_base = base;
	return 0;
}

static int ufs_qcom_op_runtime_config(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);
	int i;

	static_assert(OPR_MAX * QCOM_OPR_SIZE == QCOM_OPR_STRIDE);
	if (!hba->mcq_base || IS_ERR_OR_NULL(host->mcq_sqd))
		return -EINVAL;
	for (i = 0; i < OPR_MAX; i++) {
		struct ufshcd_mcq_opr_info_t *opr = &hba->mcq_opr[i];

		opr->offset = host->mcq_delta + QCOM_OPR_SIZE * i;
		opr->stride = QCOM_OPR_STRIDE;
		opr->base = host->mcq_sqd + QCOM_OPR_SIZE * i;
	}
	return 0;
}

static int ufs_qcom_get_outstanding_cqs(struct ufs_hba *hba, unsigned long *ocqs)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);

	if (!hba->mcq_base || IS_ERR_OR_NULL(host->mcq_vs))
		return -EINVAL;
	*ocqs = readl(host->mcq_vs + UFS_MEM_CQIS_VS);
	return 0;
}

static void ufs_qcom_dump_window(void __iomem *base, resource_size_t size,
				 size_t limit, const char *prefix)
{
	size_t bytes = min_t(resource_size_t, size, limit);
	size_t offset, pos, len;
	u32 *regs;

	if (IS_ERR_OR_NULL(base) || !ufs_qcom_window_fits(size, 0, bytes))
		return;
	regs = kmalloc(1024, GFP_ATOMIC);
	if (!regs)
		return;
	for (offset = 0; offset < bytes; offset += len) {
		len = min_t(size_t, bytes - offset, 1024);
		for (pos = 0; pos < len; pos += 4)
			regs[pos / 4] = readl(base + offset + pos);
		pr_err("%s offset %#zx\n", prefix, offset);
		print_hex_dump(KERN_ERR, prefix, DUMP_PREFIX_OFFSET,
			       16, 4, regs, len, false);
	}
	kfree(regs);
}

static void ufs_qcom_dump_mcq_hci_regs(struct ufs_hba *hba)
{
	struct ufs_qcom_host *host = ufshcd_get_variant(hba);

	ufs_qcom_dump_window(hba->mcq_base, host->mcq_cfg_bytes, 0x800, "MCQ HCI ");
	ufs_qcom_dump_window(host->mcq_vs, host->mcq_vs_bytes, 0x10, "MCQ VS ");
	ufs_qcom_dump_window(host->mcq_sqd, host->mcq_sqd_bytes, 0x2000, "MCQ SQD ");
}
