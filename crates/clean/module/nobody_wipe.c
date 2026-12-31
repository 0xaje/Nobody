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
 * `swaps=PATH` names a file of values to replace in every marked page that is in use. The cleaner has replaced what it can
 * see, but messages the kernel still holds, and virtax's own agent, which runs outside the container and keeps the
 * machine's variables, are out of its sight. Longer values come first in the file, as one can begin with another. Each entry is a length, the real
 * value and one as long to put in its place. All bytes but the lengths are inverted, so that neither the file nor this
 * module's copy of it is a place where the value stands. A value can also lie across two pages that only a process sees
 * side by side, or in a page that a process was given after the map was made: those are looked for first, by the
 * processes' own addresses. What is left at the end of a page after that is the beginning of a value whose end is gone,
 * and is replaced as far as it goes.
 *
 * Loading it does the work and always "fails" with -ECANCELED, so that it never stays in the copy. How it went is in the
 * kernel's log. The outside check that follows judges the result, not this module.
 */
#include <linux/fdtable.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/hash.h>
#include <linux/highmem.h>
#include <linux/kernel_read_file.h>
#include <linux/ktime.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/net.h>
#include <linux/sched.h>
#include <linux/sched/mm.h>
#include <linux/sched/signal.h>
#include <linux/skbuff.h>
#include <linux/string.h>
#include <linux/unaligned.h>
#include <linux/vmalloc.h>
#include <linux/workqueue.h>
#include <net/sock.h>
#include <net/tcp.h>

static char *hint;
module_param(hint, charp, 0400);
MODULE_PARM_DESC(hint, "a file with one bit for each page frame, set where the page holds anything");

static char *swaps;
module_param(swaps, charp, 0400);
MODULE_PARM_DESC(swaps, "a file of values to replace, inverted");

static u8 *pairs;
static size_t pairs_size;
static unsigned long replaced, across, cut, blocks;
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

/*
 * Small blocks the kernel has freed keep what was in them, inside pages that are still in use. Blocks of each size and
 * kind are taken until they come from pages that held nothing before, then cleared and given back.
 */
static void small_blocks(size_t size, gfp_t kind)
{
	void **last = NULL, **block;
	int fresh = 0, count = 0;

	while (fresh < 64 && count < 1 << 15) {
		block = kmalloc(size, kind | __GFP_NOWARN | __GFP_NORETRY | __GFP_NOMEMALLOC);
		if (!block)
			break;
		fresh = marked(page_to_pfn(virt_to_page(block))) ? 0 : fresh + 1;
		*block = last;
		last = block;
		count++;
	}
	while (last) {
		block = last;
		last = *block;
		memset(block, 0, size);
		kfree(block);
	}
	blocks += count;
}

/* Short messages have a store of their own. */
static void message_heads(void)
{
	struct sk_buff *skb, *last = NULL;
	int fresh = 0, count = 0;

	while (fresh < 64 && count < 1 << 14) {
		skb = alloc_skb(128, __GFP_NOWARN | __GFP_NORETRY | __GFP_NOMEMALLOC);
		if (!skb)
			break;
		fresh = marked(page_to_pfn(virt_to_page(skb->head))) ? 0 : fresh + 1;
		skb->next = last;
		last = skb;
		count++;
	}
	while (last) {
		skb = last;
		last = skb->next;
		skb->next = NULL;
		memset(skb->head, 0, skb_end_offset(skb));
		kfree_skb(skb);
	}
	blocks += count;
}

static long own_blocks(void *unused)
{
	static const size_t sizes[] = { 32, 64, 96, 128, 192, 256, 512, 1024, 2048, 4096, 8192 };
	static const gfp_t kinds[] = { 0, __GFP_ACCOUNT, __GFP_RECLAIMABLE };
	int i;

	for (i = 0; i < ARRAY_SIZE(sizes) * ARRAY_SIZE(kinds); i++) {
		small_blocks(sizes[i / ARRAY_SIZE(kinds)], kinds[i % ARRAY_SIZE(kinds)]);
		cond_resched();
	}
	message_heads();
	return 0;
}

static bool is_inverted(const u8 *at, const u8 *inverted, size_t length)
{
	while (length--)
		if ((u8)~*at++ != *inverted++)
			return false;
	return true;
}

/*
 * The entries by a hash of their first four bytes, in the order of the file: every form of every value is in it, so looking
 * through all of them at each place takes minutes. Places are counted from one, and zero ends a chain.
 */
#define START_BITS 16
static struct link {
	u32 entry, next;
} *links;
static u32 starts[1 << START_BITS];

static u32 start_of(u32 bytes)
{
	return hash_32(bytes, START_BITS);
}

static int learn_starts(void)
{
	size_t entry, count = 0;
	u32 *start;

	for (entry = 0; entry < pairs_size && pairs[entry]; entry += 1 + 2 * pairs[entry]) {
		if (entry + 1 + 2 * pairs[entry] > pairs_size)
			return -EINVAL;
		count++;
	}
	links = vmalloc_array(count + 1, sizeof(*links));
	if (!links)
		return -ENOMEM;
	count = 0;
	for (entry = 0; entry < pairs_size && pairs[entry]; entry += 1 + 2 * pairs[entry])
		links[++count].entry = entry;
	/* From the last to the first, as each is put before those already in its chain. */
	for (; count; count--) {
		entry = links[count].entry;
		if (pairs[entry] < 4)
			continue;
		start = &starts[start_of(~get_unaligned((u32 *)(pairs + entry + 1)))];
		links[count].next = *start;
		*start = count;
	}
	return 0;
}

/* Shorter beginnings of a value can be other text. */
#define TELLING 12

static void replace_at(u8 *at, size_t room, bool to_page_end)
{
	size_t i;
	u32 link;

	for (link = starts[start_of(get_unaligned((u32 *)at))]; link; link = links[link].next) {
		const size_t length = pairs[links[link].entry];
		const u8 *real = pairs + links[link].entry + 1;

		if (to_page_end && length > room && room >= TELLING && is_inverted(at, real, room)) {
			for (i = 0; i < room; i++)
				at[i] = ~real[length + i];
			cut++;
			return;
		}
		if (length > room || !is_inverted(at, real, length))
			continue;
		for (i = 0; i < length; i++)
			at[i] = ~real[length + i];
		replaced++;
		return;
	}
}

/* A value can go on in the next page where both are one piece of the kernel's memory. */
static void replace_in(struct page *page, bool with_next)
{
	u8 *at = page_address(page);
	const size_t room = with_next ? 2 * PAGE_SIZE : PAGE_SIZE;
	size_t place;

	for (place = 0; place < PAGE_SIZE && place + 4 <= room; place++)
		if (starts[start_of(get_unaligned((u32 *)(at + place)))])
			replace_at(at + place, room - place, !with_next);
}

/* No value is longer than its length, one byte, can say. */
#define SIDE 254

/* Replaces the values that begin in the one page and end in the other. */
static void replace_between(struct page *first, struct page *second)
{
	static u8 both[2 * SIDE], was[2 * SIDE];
	u8 *end = (u8 *)page_address(first) + PAGE_SIZE - SIDE, *begin = page_address(second);
	const unsigned long before = replaced;
	size_t place;

	memcpy(both, end, SIDE);
	memcpy(both + SIDE, begin, SIDE);
	memcpy(was, both, sizeof(both));
	for (place = 0; place < SIDE; place++)
		if (starts[start_of(get_unaligned((u32 *)(both + place)))])
			replace_at(both + place, sizeof(both) - place, false);
	/* Only what changed is written, as the process may be writing beside it. */
	for (place = 0; replaced != before && place < SIDE; place++) {
		if (both[place] != was[place])
			end[place] = both[place];
		if (both[SIDE + place] != was[SIDE + place])
			begin[place] = both[SIDE + place];
	}
	across += replaced - before;
	memzero_explicit(both, sizeof(both));
	memzero_explicit(was, sizeof(was));
}

/* The process's own page at this address, or none: a page that is not there is not made, and a file's is not its own. */
static struct page *page_there(struct mm_struct *mm, unsigned long at)
{
	struct page *page;

	if (get_user_pages_remote(mm, at, 1, FOLL_NOFAULT | FOLL_FORCE, &page, NULL) != 1)
		return NULL;
	if (PageAnon(page))
		return page;
	put_page(page);
	return NULL;
}

static void in_process(struct mm_struct *mm)
{
	struct vm_area_struct *vma;

	mmap_read_lock(mm);
	VMA_ITERATOR(vmas, mm, 0);
	for_each_vma(vmas, vma) {
		struct page *last = NULL, *page;
		unsigned long at;

		/* Memory that processes share the cleaner has seen as a whole. */
		if (vma->vm_flags & (VM_SHARED | VM_IO | VM_PFNMAP | VM_MIXEDMAP))
			continue;
		for (at = vma->vm_start; at < vma->vm_end; at += PAGE_SIZE) {
			page = page_there(mm, at);
			if (last && page)
				replace_between(last, page);
			/*
			 * Whether it is marked or not: when a process starts another, a page of its own can move to a place that
			 * held nothing when the map was made, and only the page it left is marked.
			 */
			if (last) {
				replace_in(last, false);
				put_page(last);
			}
			last = page;
			cond_resched();
		}
		if (last) {
			replace_in(last, false);
			put_page(last);
		}
	}
	mmap_read_unlock(mm);
}

static void in_processes(void)
{
	struct task_struct *task, *next;
	struct mm_struct *mm;

	rcu_read_lock();
	task = &init_task;
	get_task_struct(task);
	do {
		rcu_read_unlock();
		mm = get_task_mm(task);
		if (mm) {
			in_process(mm);
			mmput(mm);
		}
		rcu_read_lock();
		/* One that ended meanwhile has no next: the round that follows this one finds the rest. */
		next = pid_alive(task) ? next_task(task) : &init_task;
		get_task_struct(next);
		put_task_struct(task);
		task = next;
	} while (task != &init_task);
	put_task_struct(task);
	rcu_read_unlock();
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

	if (swaps) {
		void *text = NULL;
		ssize_t size = kernel_read_file_from_path(swaps, 0, &text, SZ_8M, NULL, READING_UNKNOWN);

		if (size < 0) {
			vfree(read);
			return size;
		}
		pairs = text;
		pairs_size = size;
		size = learn_starts();
		if (size) {
			memzero_explicit(pairs, pairs_size);
			vfree(pairs);
			vfree(read);
			return size;
		}
	}
	for_each_online_cpu(cpu)
		work_on_cpu(cpu, own_blocks, NULL);
	send_buffers();
	for_each_online_cpu(cpu)
		work_on_cpu(cpu, own_pages, NULL);

	if (pairs)
		in_processes();

	for_each_set_bit(pfn, bits, frames) {
		struct page *page;
		struct zone *zone;
		bool in_use;

		if (!pfn_valid(pfn))
			continue;
		page = pfn_to_page(pfn);
		zone = page_zone(page);
		seen++;
		spin_lock_irqsave(&zone->lock, flags);
		in_use = !is_free(pfn);
		if (!in_use) {
			clear_frame(page);
			cleared++;
		}
		spin_unlock_irqrestore(&zone->lock, flags);
		if (in_use && pairs)
			replace_in(page, pfn + 1 < frames && pfn_valid(pfn + 1) && PageCompound(page) &&
						 compound_head(page) == compound_head(page + 1));
		cond_resched();
	}
	vfree(read);
	if (pairs)
		memzero_explicit(pairs, pairs_size);
	vfree(pairs);
	vfree(links);
	pr_info("nobody_wipe: marked=%lu cleared=%lu kept_back=%lu buffers=%lu buffers_left=%lu blocks=%lu replaced=%lu across=%lu cut=%lu ms=%lld\n",
		seen, cleared, kept_back, buffers, buffers_left, blocks, replaced, across, cut, ktime_ms_delta(ktime_get(), began));
	return -ECANCELED;
}

module_init(nobody_wipe_init);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Clears freed memory in a sealed copy, then does not stay");
