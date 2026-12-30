// SPDX-License-Identifier: GPL-2.0-only
/*
 * nobody_wipe: clears what freed memory still holds, inside a sealed copy of a machine.
 *
 * `hint=PATH` names a file with one bit for each page frame, set where the page holds anything, as seen from outside.
 * For each of those pages it asks the kernel's allocator, under its lock, whether the page is free, and clears it where
 * it lies. Nothing is allocated in bulk: in a fork the first use of a page is slow, and so is that of the kernel's
 * description of it, so taking all free memory starves the machine for as long as that lasts.
 *
 * The kernel also keeps, for each thread, the buffer it last sent from over the network, with what was sent still in it.
 * Those of stopped threads are cleared too, where the thread is the only holder left and so nothing will read them.
 *
 * Loading it does the work and always "fails" with -ECANCELED, so that it never stays in the copy. How it went is in the
 * kernel's log. The outside check that follows judges the result, not this module.
 */
#include <linux/fs.h>
#include <linux/highmem.h>
#include <linux/kernel_read_file.h>
#include <linux/ktime.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/vmalloc.h>
#include <linux/workqueue.h>

static char *hint;
module_param(hint, charp, 0400);
MODULE_PARM_DESC(hint, "a file with one bit for each page frame, set where the page holds anything");

static unsigned long *bits;
static unsigned long frames, kept_back, buffers, buffers_left;

static bool marked(unsigned long pfn)
{
	return pfn < frames && test_bit(pfn, bits);
}

static void clear_frame(struct page *page)
{
	void *at = kmap_local_page(page);

	clear_page(at);
	kunmap_local(at);
}

/*
 * Each processor keeps free pages of its own, in a list for each kind of use and each size up to eight pages, that only
 * it hands out and that the allocator does not call free. They are taken, cleared and given back. Asked without reclaim, so nothing is pushed out.
 */
static long own_pages(void *unused)
{
	static const gfp_t kinds[] = { __GFP_HIGHMEM | __GFP_MOVABLE, __GFP_RECLAIMABLE, 0 };
	struct page *page, *next;
	LIST_HEAD(pages);
	int turn, i, order;

	for (turn = 0; turn < ARRAY_SIZE(kinds) * (PAGE_ALLOC_COSTLY_ORDER + 1); turn++) {
		order = turn / ARRAY_SIZE(kinds);
		for (i = 0; i < 1024 >> order; i++) {
			page = alloc_pages(kinds[turn % ARRAY_SIZE(kinds)] | __GFP_NOWARN | __GFP_NORETRY |
					   __GFP_NOMEMALLOC, order);
			if (!page)
				break;
			set_page_private(page, order);
			list_add(&page->lru, &pages);
		}
	}
	list_for_each_entry_safe(page, next, &pages, lru) {
		order = page_private(page);
		for (i = 0; i < 1 << order; i++) {
			if (marked(page_to_pfn(page + i))) {
				clear_frame(page + i);
				kept_back++;
			}
		}
		list_del(&page->lru);
		set_page_private(page, 0);
		__free_pages(page, order);
	}
	return 0;
}

/* Whether the page lies in a block of the allocator's free lists. Its zone's lock is held. */
static bool is_free(unsigned long pfn)
{
	unsigned int order;

	for (order = 0; order <= MAX_PAGE_ORDER; order++) {
		struct page *head = pfn_to_page(pfn & ~((1UL << order) - 1));

		if (PageBuddy(head))
			return page_private(head) >= order;
	}
	return false;
}

static void send_buffers(void)
{
	struct task_struct *process, *thread;

	rcu_read_lock();
	for_each_process_thread(process, thread) {
		struct page *page = READ_ONCE(thread->task_frag.page);
		int i;

		if (!page)
			continue;
		/* A thread that is not stopped may be writing into it. A second holder is a message not yet read. */
		if (!task_is_stopped(thread) || page_count(page) != 1) {
			buffers_left++;
			pr_info("nobody_wipe left the buffer of %s (%d) at frame %lu: stopped=%d holders=%d\n",
				thread->comm, thread->pid, page_to_pfn(page), task_is_stopped(thread), page_count(page));
			continue;
		}
		for (i = 0; i < compound_nr(page); i++)
			clear_frame(page + i);
		buffers++;
	}
	rcu_read_unlock();
}

static int __init nobody_wipe_init(void)
{
	unsigned long pfn, flags, seen = 0, cleared = 0;
	void *read = NULL;
	ktime_t began;
	ssize_t got;
	int cpu;

	if (!hint)
		return -EINVAL;
	got = kernel_read_file_from_path(hint, 0, &read, SZ_64M, NULL, READING_UNKNOWN);
	if (got < 0)
		return got;
	bits = read;
	frames = got / sizeof(long) * BITS_PER_LONG;
	began = ktime_get();

	send_buffers();
	for_each_online_cpu(cpu)
		work_on_cpu(cpu, own_pages, NULL);

	for_each_set_bit(pfn, bits, frames) {
		struct page *page;
		struct zone *zone;

		if (!pfn_valid(pfn))
			continue;
		page = pfn_to_page(pfn);
		zone = page_zone(page);
		seen++;
		spin_lock_irqsave(&zone->lock, flags);
		if (is_free(pfn)) {
			clear_frame(page);
			cleared++;
		}
		spin_unlock_irqrestore(&zone->lock, flags);
		cond_resched();
	}
	vfree(read);
	pr_info("nobody_wipe: marked=%lu cleared=%lu kept_back=%lu buffers=%lu buffers_left=%lu ms=%lld\n", seen,
		cleared, kept_back, buffers, buffers_left, ktime_ms_delta(ktime_get(), began));
	return -ECANCELED;
}

module_init(nobody_wipe_init);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Clears freed memory in a sealed copy, then does not stay");
