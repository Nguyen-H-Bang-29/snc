<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, unwrap } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { BILLS_PAGE } from '#lib/bills.js';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { stateLabel } from '#lib/bills.js';
	import { formatDateTime, formatVnd } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// Pages after the first are appended here; both reset when the filter reloads the data.
	let bills = $derived(data.bills);
	let cursor = $derived(data.cursor);
	let loading = $state(false);
	let message = $state<string | null>(null);

	async function more(): Promise<void> {
		if (cursor === null) return;
		loading = true;
		message = null;
		try {
			const page = await unwrap(
				api.GET('/bills', {
					params: { query: { include_settled: data.all, limit: BILLS_PAGE, cursor } }
				})
			);
			bills = [...bills, ...page.items];
			cursor = page.next_cursor;
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			loading = false;
		}
	}

	async function toggleAll(e: Event): Promise<void> {
		const checked = (e.currentTarget as HTMLInputElement).checked;
		await goto(checked ? '/bills?all=1' : '/bills', { replaceState: true });
	}
</script>

<svelte:head>
	<title>Hoá đơn · SNC</title>
</svelte:head>

<PageHeader title="Hoá đơn" />

<main>
	<a class="primary create" href="/bills/new">Tạo hoá đơn</a>
	<label class="all">
		<input type="checkbox" checked={data.all} onchange={toggleAll} />
		Hiện cả hoá đơn đã xong và đã huỷ
	</label>

	<ul>
		{#each bills as b (b.id)}
			{@const mine = b.creditor.id === data.me.id}
			<li>
				<a href="/bills/{b.id}" class="bill" class:done={b.state !== 'open'}>
					<div class="top">
						<span class="title">{b.title}</span>
						<span class="total">{formatVnd(b.total_vnd)}</span>
					</div>
					<div class="meta">
						<span>
							#{b.no} · {mine ? 'Bạn nhận' : b.creditor.display_name} · {formatDateTime(
								b.created_at
							)}
						</span>
						<span class="state {b.state}">
							{#if b.state === 'open' && mine}
								{b.paid_count}/{b.share_count} đã trả
							{:else if b.state === 'open' && b.my_share !== null}
								{b.my_share.status === 'paid'
									? 'Bạn đã trả'
									: `Bạn nợ ${formatVnd(b.my_share.amount_vnd)}`}
							{:else}
								{stateLabel(b.state)}
							{/if}
						</span>
					</div>
				</a>
			</li>
		{:else}
			<li class="empty">{data.all ? 'Chưa có hoá đơn nào.' : 'Không có hoá đơn nào đang mở.'}</li>
		{/each}
	</ul>
	{#if cursor !== null}
		<button type="button" class="secondary" disabled={loading} onclick={more}>
			{loading ? 'Đang tải…' : 'Xem thêm'}
		</button>
	{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</main>

<style>
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.create {
		display: grid;
		place-items: center;
		text-decoration: none;
	}
	.all {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		min-height: var(--tap);
		font-size: var(--text-sm);
		font-weight: 400;
	}
	.all input {
		width: 20px;
		height: 20px;
		accent-color: var(--c-court);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	.bill {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
		padding: var(--space-3) var(--space-4);
		border-radius: var(--radius-lg);
		background: var(--c-surface);
		box-shadow: var(--shadow-card);
		color: var(--c-ink);
		text-decoration: none;
	}
	.bill.done {
		opacity: 0.7;
	}
	.top,
	.meta {
		display: flex;
		justify-content: space-between;
		gap: var(--space-3);
	}
	.title {
		font-weight: 700;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.total {
		font-weight: 700;
		font-variant-numeric: tabular-nums;
	}
	.meta {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.state {
		white-space: nowrap;
		font-weight: 600;
	}
	.state.open {
		color: var(--c-owe);
	}
	.state.settled {
		color: var(--c-court);
	}
	.empty {
		color: var(--c-ink-soft);
	}
</style>
