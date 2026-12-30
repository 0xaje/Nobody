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
 * Those of stopped threads are cleared too, but for the parts that a message not yet read still uses.
 *
 * Loading it does the work and always "fails" with -ECANCELED, so that it never stays in the copy. How it went is in the
 * kernel's log. The outside check that follows judges the result, not this module.
 */
#include <linux/fdtable.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/highmem.h>
#include <linux/kernel_read_file.h>
#include <linux/ktime.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/net.h>
#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/skbuff.h>
#include <linux/vmalloc.h>
#include <linux/workqueue.h>
#include <net/sock.h>
#include <net/tcp.h>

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

/* The parts of one buffer that messages still use. One bit is eight bytes. */
#define MOST_BYTES (PAGE_SIZE << 3)
static struct {
	struct page *page;
	struct sock *seen[256];
	int seen_count, uses;
	bool unsure;
	DECLARE_BITMAP(used, MOST_BYTES / 8);
} look;

static void look_at(struct sk_buff *skb)
{
	int i;

	/* What a message is made of can be shared with another, which then holds the buffer once for both. */
	if (skb_cloned(skb))
		look.unsure = true;
	if (skb_has_frag_list(skb))
		look.unsure = true;
	for (i = 0; i < skb_shinfo(skb)->nr_frags; i++) {
		const skb_frag_t *frag = &skb_shinfo(skb)->frags[i];
		unsigned long from;

		if (skb_frag_is_net_iov(frag) || compound_head(skb_frag_page(frag)) != look.page)
			continue;
		from = (skb_frag_page(frag) - look.page) * PAGE_SIZE + skb_frag_off(frag);
		if (from + skb_frag_size(frag) > MOST_BYTES) {
			look.unsure = true;
			continue;
		}
		bitmap_set(look.used, from / 8, DIV_ROUND_UP(from % 8 + skb_frag_size(frag), 8));
		look.uses++;
	}
}

static int look_in_file(const void *unused, struct file *file, unsigned int fd)
{
	struct socket *socket = sock_from_file(file);
	struct sock *sk = socket ? socket->sk : NULL;
	struct sk_buff *skb;
	struct rb_node *node;
	int i;

	if (!sk || (sk->sk_family != AF_INET && sk->sk_family != AF_INET6) || sk->sk_protocol != IPPROTO_TCP ||
	    sk->sk_type != SOCK_STREAM)
		return 0;
	for (i = 0; i < look.seen_count; i++)
		if (look.seen[i] == sk)
			return 0;
	if (look.seen_count == ARRAY_SIZE(look.seen)) {
		look.unsure = true;
		return 0;
	}
	look.seen[look.seen_count++] = sk;

	bh_lock_sock(sk);
	if (sock_owned_by_user(sk)) {
		look.unsure = true;
	} else if (sk->sk_state != TCP_LISTEN) {
		skb_queue_walk(&sk->sk_receive_queue, skb)
			look_at(skb);
		skb_queue_walk(&sk->sk_write_queue, skb)
			look_at(skb);
		for (node = rb_first(&sk->tcp_rtx_queue); node; node = rb_next(node))
			look_at(rb_to_skb(node));
		for (node = rb_first(&tcp_sk(sk)->out_of_order_queue); node; node = rb_next(node))
			look_at(rb_to_skb(node));
	}
	bh_unlock_sock(sk);
	return 0;
}

static void send_buffers(void)
{
	struct task_struct *process, *thread, *other, *one;

	rcu_read_lock();
	for_each_process_thread(process, thread) {
		struct page *page = READ_ONCE(thread->task_frag.page);
		unsigned long i;
		int holders;

		if (!page)
			continue;
		holders = page_count(page);
		memset(&look, 0, sizeof(look));
		look.page = page;
		if (holders > 1) {
			for_each_process_thread(other, one) {
				if (!thread_group_leader(one))
					continue;
				task_lock(one);
				if (one->files) {
					local_bh_disable();
					iterate_fd(one->files, 0, look_in_file, NULL);
					local_bh_enable();
				}
				task_unlock(one);
			}
		}
		/*
		 * A thread that is not stopped may be writing into it, and a holder that was not found may still read from
		 * it: then it is left as it is, and the outside check decides.
		 */
		if (!task_is_stopped(thread) || compound_nr(page) * PAGE_SIZE > MOST_BYTES || look.unsure ||
		    look.uses + 1 != holders || page_count(page) != holders) {
			buffers_left++;
			pr_info("nobody_wipe left the buffer of %s (%d) at frame %lu: stopped=%d holders=%d found=%d unsure=%d\n",
				thread->comm, thread->pid, page_to_pfn(page), task_is_stopped(thread), holders, look.uses,
				look.unsure);
			continue;
		}
		for (i = 0; i < compound_nr(page); i++) {
			u64 *at = kmap_local_page(page + i);
			unsigned int word;

			for (word = 0; word < PAGE_SIZE / 8; word++)
				if (!test_bit(i * (PAGE_SIZE / 8) + word, look.used))
					at[word] = 0;
			kunmap_local(at);
		}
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
