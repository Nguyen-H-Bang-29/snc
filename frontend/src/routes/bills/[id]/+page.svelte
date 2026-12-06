<script lang="ts">
	import { page } from '$app/state';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import EditButton from '#lib/components/EditButton.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import PayShare from '#lib/components/PayShare.svelte';
	import { logText, logWhen, remindText, stateLabel } from '#lib/bills.js';
	import { formatDateTime, formatVnd } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// Mutations return the updated Bill; keep it locally instead of refetching.
	let bill = $derived(data.bill);
	const isCreditor = $derived(bill.creditor.id === data.meId);
	const voided = $derived(bill.state === 'voided');
	const mine = $derived(
		bill.my_share !== null && !bill.my_share.is_creditor ? bill.my_share : null
	);
	const debtors = $derived(bill.shares.filter((s) => !s.is_creditor));
	const unpaidCount = $derived(debtors.filter((s) => s.status === 'unpaid').length);

	let busy = $state(false);
	let message = $state<string | null>(null);
	let notice = $state<string | null>(null);
	let confirmVoid = $state(false);
	let reason = $state('');

	async function run(action: () => Promise<void>): Promise<void> {
		busy = true;
		message = null;
		notice = null;
		try {
			await action();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	/** C2 (own share) and C3 (creditor marks anyone's). */
	const setStatus = (debtorId: string, status: Schemas['ShareStatus']): Promise<void> =>
		run(async () => {
			bill = await unwrap(
				api.PUT('/bills/{id}/shares/{debtor_id}/status', {
					params: { path: { id: bill.id, debtor_id: debtorId } },
					body: { status }
				})
			);
		});

	const voidBill = (): Promise<void> =>
		run(async () => {
			const body = reason.trim() === '' ? {} : { reason: reason.trim() };
			bill = await unwrap(
				api.POST('/bills/{id}/void', { params: { path: { id: bill.id } }, body })
			);
			confirmVoid = false;
		});

	/** C6: native share sheet when available, else clipboard. */
	async function remind(): Promise<void> {
		notice = null;
		const text = remindText(bill, `${page.url.origin}/bills/${bill.id}`);
		if (typeof navigator.share === 'function') {
			try {
				await navigator.share({ text });
				return;
			} catch (e: unknown) {
				if (e instanceof DOMException && e.name === 'AbortError') return;
			}
		}
		try {
			await navigator.clipboard.writeText(text);
			notice = 'Đã sao chép, dán vào nhóm chat.';
		} catch {
			notice = 'Không sao chép được.';
		}
	}
</script>

<svelte:head>
	<title>{bill.title} · SNC</title>
</svelte:head>

<PageHeader title="Hoá đơn" level="p" />

<main>
	<header class="hero" class:voided>
		{#if bill.state !== 'open'}<p class="banner {bill.state}">{stateLabel(bill.state)}</p>{/if}
		<p class="no">HĐ #{bill.no} · {bill.split === 'equal' ? 'chia đều' : 'từng người'}</p>
		<div class="title-row">
			<h1>{bill.title}</h1>
			{#if bill.editable}
				<EditButton label="Sửa hoá đơn" href="/bills/{bill.id}/edit" />
			{/if}
		</div>
		<p class="total">{formatVnd(bill.total_vnd)}</p>
		<p class="meta">
			Người nhận: <strong>{isCreditor ? 'bạn' : bill.creditor.display_name}</strong> · {formatDateTime(
				bill.created_at
			)}
		</p>
		{#if bill.event !== null}
			<a class="event" href="/events/{bill.event.id}">{bill.event.title}</a>
		{/if}
	</header>

	{#if mine !== null}
		<PayShare
			{bill}
			share={mine}
			{busy}
			onstatus={(s: Schemas['ShareStatus']) => setStatus(mine.debtor.id, s)}
		/>
	{/if}

	<section class="card" aria-labelledby="shares-h">
		<h2 id="shares-h">
			Đã trả {debtors.length - unpaidCount}/{debtors.length}
		</h2>
		<ul class="shares">
			{#each bill.shares as s (s.debtor.id)}
				<li>
					<div class="who">
						<span class="name">
							{s.debtor.display_name}{s.debtor.id === data.meId ? ' (bạn)' : ''}
						</span>
						<span class="sub">
							{#if s.is_creditor}
								người nhận
							{:else if bill.split === 'equal' && s.units > 1}
								{s.units} suất
							{/if}
						</span>
					</div>
					<span class="amt">{formatVnd(s.amount_vnd)}</span>
					{#if isCreditor && !voided && !s.is_creditor}
						<button
							type="button"
							class="status {s.status}"
							disabled={busy}
							aria-pressed={s.status === 'paid'}
							aria-label="{s.debtor.display_name} đã trả"
							onclick={() => setStatus(s.debtor.id, s.status === 'paid' ? 'unpaid' : 'paid')}
						>
							{s.status === 'paid' ? 'Đã trả' : 'Chưa trả'}
						</button>
					{:else}
						<span class="status {s.status}">{s.status === 'paid' ? 'Đã trả' : 'Chưa trả'}</span>
					{/if}
				</li>
			{/each}
		</ul>
		{#if bill.creditor_residue_vnd > 0}
			<p class="hint">Phần lẻ {formatVnd(bill.creditor_residue_vnd)} do người nhận chịu.</p>
		{/if}
	</section>

	{#if isCreditor && bill.state === 'open'}
		<button type="button" class="secondary" onclick={remind}>
			Nhắc {unpaidCount} người chưa trả
		</button>
	{/if}
	{#if notice}<p class="notice" role="status">{notice}</p>{/if}

	<section class="card" aria-labelledby="log-h">
		<h2 id="log-h">Lịch sử</h2>
		<ol class="log">
			{#each bill.log as e (e.id)}
				<li><time datetime={e.at}>{logWhen(e)}</time> {logText(e)}</li>
			{/each}
		</ol>
	</section>

	{#if isCreditor && !voided}
		{#if confirmVoid}
			<div class="confirm">
				<p>Huỷ hoá đơn? Nó vẫn xem được nhưng không còn tính nợ.</p>
				<label for="void-reason">Lý do (không bắt buộc)</label>
				<input id="void-reason" type="text" maxlength="200" bind:value={reason} />
				<div class="pair">
					<button
						type="button"
						class="secondary"
						disabled={busy}
						onclick={() => (confirmVoid = false)}
					>
						Thôi
					</button>
					<button type="button" class="danger" disabled={busy} onclick={voidBill}>
						Huỷ hoá đơn
					</button>
				</div>
			</div>
		{:else}
			<button type="button" class="link danger-link" onclick={() => (confirmVoid = true)}>
				Huỷ hoá đơn…
			</button>
		{/if}
	{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</main>

<style>
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.hero {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}
	.hero p,
	.hero h1 {
		margin: 0;
	}
	.banner {
		align-self: flex-start;
		padding: 2px var(--space-3);
		border-radius: 999px;
		font-weight: 800;
		font-size: var(--text-sm);
	}
	.banner.settled {
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.banner.voided {
		background: var(--c-danger-soft);
		color: var(--c-danger);
	}
	.no {
		font-size: var(--text-xs);
		font-weight: 700;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--c-court);
	}
	.title-row {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
		gap: var(--space-3);
	}
	h1 {
		font-size: var(--text-hero);
		font-weight: 800;
		line-height: 1.1;
		letter-spacing: -0.02em;
	}
	.voided h1 {
		text-decoration: line-through;
		color: var(--c-ink-soft);
	}
	.total {
		font-size: var(--text-lg);
		font-weight: 700;
	}
	.meta {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.event {
		align-self: flex-start;
		font-weight: 600;
		color: var(--c-court);
	}
	h2 {
		margin: 0 0 var(--space-2);
		font-size: var(--text-base);
		font-weight: 800;
	}
	.shares,
	.log {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.shares li {
		display: grid;
		grid-template-columns: 1fr auto auto;
		align-items: center;
		gap: var(--space-3);
		min-height: 52px;
		border-top: 1px solid var(--c-line);
	}
	.who {
		display: flex;
		flex-direction: column;
		min-width: 0;
	}
	.name {
		font-weight: 600;
	}
	.sub {
		font-size: var(--text-xs);
		color: var(--c-ink-soft);
	}
	.amt {
		font-variant-numeric: tabular-nums;
	}
	.status {
		min-width: 5.5rem;
		padding: var(--space-1) var(--space-3);
		border: 0;
		border-radius: 999px;
		font: inherit;
		font-size: var(--text-sm);
		font-weight: 700;
		text-align: center;
	}
	button.status {
		min-height: var(--tap);
		cursor: pointer;
	}
	.status.paid {
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.status.unpaid {
		background: var(--c-owe-soft);
		color: var(--c-owe);
	}
	.hint {
		margin: var(--space-2) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.log li {
		padding: var(--space-1) 0;
		font-size: var(--text-sm);
	}
	.log time {
		color: var(--c-ink-soft);
		font-variant-numeric: tabular-nums;
		margin-right: var(--space-2);
	}
	.notice {
		margin: 0;
		color: var(--c-court);
		font-weight: 600;
	}
	.confirm {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	.confirm p {
		margin: 0;
		font-weight: 600;
		color: var(--c-danger);
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: var(--space-2);
	}
	.danger-link {
		align-self: flex-start;
		color: var(--c-danger);
	}
</style>
