// SPDX-License-Identifier: GPL-2.0-only
/* Host model for locked DMA buffer iteration. Uses synthetic objects only. */
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

struct priv_buf { char *buf; size_t size, offset; };
struct dma_buf_priv { struct priv_buf *priv_buf; int count; size_t size; };
struct dma_resv { bool busy, locked; };
struct dma_resv_iter { int index; };
struct dma_fence;
struct ops {
	const char *(*get_driver_name)(struct dma_fence *);
	const char *(*get_timeline_name)(struct dma_fence *);
};
struct dma_fence { struct ops *ops; };
struct dma_buf_attachment { const char *dev; };
struct file { unsigned f_flags, f_mode; unsigned long i_ino; };
struct dma_buf {
	struct dma_resv *resv;
	struct file *file;
	const char *name, *exp_name;
	int name_lock;
	size_t size;
	struct dma_buf_attachment attachments;
};

static const char *label(struct dma_fence *fence) { return "test"; }
static struct ops ops = { label, label };
static struct dma_fence fake_fence = { &ops };
static struct dma_resv reservations[3];
static struct dma_buf objects[3];
static struct file file;
static int refs, busy, early, failures, n;
static bool atomic_context;

#define pr_err(...) (failures++)
#define pr_warn_ratelimited(...) (busy++)
#define in_task() true
#define preemptible() (!atomic_context)
#define file_inode(f) (f)
#define file_count(f) 1L
#define dev_name(d) (d)
#define dma_fence_is_signaled(f) true
#define spin_lock(p) assert(++*(p) == 1)
#define spin_unlock(p) assert(--*(p) == 0)
#define list_for_each_entry(p, head, node) for ((p) = (head); (p); (p) = NULL)
#define dma_resv_for_each_fence(it, obj, usage, f) \
	for ((it)->index = 0, (f) = &fake_fence; (obj)->locked && !(it)->index; (it)->index++)

static int scnprintf(char *buf, size_t size, const char *fmt, ...)
{
	int ret;
	va_list ap;

	va_start(ap, fmt);
	ret = vsnprintf(buf, size, fmt, ap);
	va_end(ap);
	assert(ret >= 0);
	return !size ? 0 : (size_t)ret < size ? ret : (int)size - 1;
}

static bool dma_resv_trylock(struct dma_resv *resv)
{
	assert(!resv->locked && refs == 1);
	if (resv->busy)
		return false;
	resv->locked = true;
	return true;
}

static void dma_resv_unlock(struct dma_resv *resv)
{
	assert(resv->locked);
	resv->locked = false;
}

static struct dma_buf *dma_buf_iter_begin(void)
{
	assert(!refs);
	refs = !!n;
	return n ? objects : NULL;
}

static struct dma_buf *dma_buf_iter_next(struct dma_buf *obj)
{
	assert(refs == 1 && !obj->resv->locked && !obj->name_lock);
	if (obj + 1 != objects + n)
		return obj + 1;
	refs--;
	return NULL;
}

static void dma_buf_put(struct dma_buf *obj)
{
	assert(refs == 1 && !obj->resv->locked && !obj->name_lock);
	refs--;
	early++;
}

#include "memory.inc"

int main(void)
{
	unsigned char data[1025];

	for (int i = 0; i < 3; i++)
		objects[i] = (struct dma_buf){ &reservations[i], &file, "test", "export", 0, 4096,
					       { "device" } };
	md_dma_buf_info((char *)data, 1024);
	assert(!refs && strstr((char *)data, "Total 0 objects"));
	n = 3;
	atomic_context = true;
	data[0] = 0x55;
	md_dma_buf_info((char *)data, 1024);
	assert(!refs && data[0] == 0x55);
	atomic_context = false;
	reservations[1].busy = true;
	md_dma_buf_info((char *)data, 1024);
	assert(!refs && busy == 1 && !early && strstr((char *)data, "Total 2 objects, 8192 bytes"));
	reservations[1].busy = false;
	for (size_t len = 1; len <= 1024; len++) {
		memset(data, 0xa5, sizeof(data));
		md_dma_buf_info((char *)data, len);
		assert(!refs && data[len] == 0xa5 && memchr(data, 0, len));
		for (int i = 0; i < 3; i++)
			assert(!reservations[i].locked && !objects[i].name_lock);
	}
	assert(early && early == failures && strstr((char *)data, "Total 3 objects, 12288 bytes"));
	puts("PASS: DMA buffer iterator, busy skip, zero objects, truncation and reference balance (simulation)");
	return 0;
}
