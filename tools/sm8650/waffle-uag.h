/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef WAFFLE_UAG_H
#define WAFFLE_UAG_H

int waffle_sa_status(void);
int waffle_fbg_status(void);
struct cpufreq_policy;
void walt_uag_soft_limit(struct cpufreq_policy *policy, unsigned int freq);

#endif
