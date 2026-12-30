// SPDX-License-Identifier: GPL-2.0-only
/*
 * nobody_wipe: clears what freed memory still holds, inside a sealed copy of a machine.
 *
 * It takes every free page from the kernel's own allocator, which does not touch a page to hand it out, clears each one
 * that holds anything, and gives them all back. Loading it does the work and always "fails" with -ECANCELED, so that it
 * never stays in the copy. How it went is in the kernel's log.
 *
 * `hint=PATH` names a file with a bitmap of the pages that hold anything, as seen from outside. Other pages are then
 * not read, because in a fork a page's first use is slow. The outside check that follows judges the result, not this
 * module.
 */
#include <linux/fs.h>
#include <linux/highmem.h>
#include <linux/kernel_read_file.h>
#include <linux/ktime.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/sched.h>
#include <linux/vmalloc.h>

static char *hint;
module_param(hint, charp, 0400);
MODULE_PARM_DESC(hint, "a file with one bit for each page frame, set where the page holds anything");

static unsigned int spare_mib = 16;
module_param(spare_mib, uint, 0400);
MODULE_PARM_DESC(spare_mib, "free memory to leave alone, so that the machine does not run dry");

static int __init nobody_wipe_init(void)
{
	/* Without reclaim: only what is free is taken, and nothing is pushed out for it. */
	const gfp_t gfp = __GFP_HIGHMEM | __GFP_MOVABLE | __GFP_NOWARN | __GFP_NORETRY | __GFP_NOMEMALLOC;
	unsigned long taken = 0, cleared = 0, skipped = 0, spare = (unsigned long)spare_mib << (20 - PAGE_SHIFT);
	struct page *page, *next;
	unsigned long *bits = NULL;
	size_t length = 0;
	ktime_t began, held;
	LIST_HEAD(pages);

	if (hint) {
		void *read = NULL;
		ssize_t got = kernel_read_file_from_path(hint, 0, &read, SZ_64M, NULL, READING_UNKNOWN);

		if (got < 0)
			return got;
		bits = read;
		length = got;
	}
	began = ktime_get();

	/* The pages are linked through their own descriptions, so that keeping them costs no memory. */
	while (global_zone_page_state(NR_FREE_PAGES) > spare) {
		page = alloc_page(gfp);
		if (!page)
			break;
		list_add(&page->lru, &pages);
		if (!(++taken & 0x3fff))
			cond_resched();
	}

	/* What was empty from outside goes back at once: the machine is short of memory only until here. */
	list_for_each_entry_safe(page, next, &pages, lru) {
		unsigned long pfn = page_to_pfn(page);

		if (!bits || (pfn / 8 < length && test_bit(pfn, bits)))
			continue;
		list_del(&page->lru);
		__free_page(page);
		skipped++;
	}
	held = ktime_get();

	list_for_each_entry_safe(page, next, &pages, lru) {
		void *at = kmap_local_page(page);

		if (memchr_inv(at, 0, PAGE_SIZE)) {
			clear_page(at);
			cleared++;
		}
		kunmap_local(at);
		list_del(&page->lru);
		__free_page(page);
		cond_resched();
	}
	vfree(bits);
	pr_info("nobody_wipe: taken=%lu cleared=%lu not_read=%lu short_ms=%lld ms=%lld\n", taken, cleared, skipped,
		ktime_ms_delta(held, began), ktime_ms_delta(ktime_get(), began));
	return -ECANCELED;
}

module_init(nobody_wipe_init);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Clears freed memory in a sealed copy, then does not stay");
