# SPDX-License-Identifier: GPL-2.0-only

config PINCTRL_PINEAPPLE
	tristate "Qualcomm Pineapple pin controller"
	depends on GPIOLIB && OF
	select PINCTRL_MSM

config GH_TLMM_VM_MEM_ACCESS
	tristate "Qualcomm TLMM VM memory access"
	depends on PINCTRL_MSM && GH_RM_DRV && GH_MEM_NOTIFIER && GH_SECURE_VM_LOADER
