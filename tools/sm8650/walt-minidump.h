/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SM8650_WALT_MINIDUMP_H
#define SM8650_WALT_MINIDUMP_H

/* Called after WALT initializes task data. No task or module pointer is retained. */
int qcom_minidump_walt_ready(unsigned int bytes, unsigned int size,
			     unsigned int queued, unsigned int sleep);

#endif
