<script lang="ts">
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { fold } from '#lib/banks.js';
	import {
		BILL_LIMITS,
		exactTotal,
		typedVnd,
		toDraft,
		type BillFormState,
		type BillRow,
		type SplitMode
	} from '#lib/bills.js';
	import { formatVnd } from '#lib/format.js';
	import Chips from './Chips.svelte';
	import MoneyInput from './MoneyInput.svelte';

	interface Props {
		initial: BillFormState;
		creditorId: string;
		submitLabel: string;
		/** Create only (C6): offer the one-off reminder email. Nothing is sent on edit. */
		withRemind?: boolean;
		onsubmit: (draft: Schemas['BillDraft'], remind: boolean) => Promise<void>;
	}

	let { initial, creditorId, submitLabel, withRemind = false, onsubmit }: Props = $props();

	const SPLITS = [
		{ value: 'equal', label: 'Chia đều' },
		{ value: 'exact', label: 'Nhập từng người' }
	] as const satisfies readonly { value: SplitMode; label: string }[];
	/** Debounce for the live preview (one request per pause in typing). */
	const PREVIEW_DELAY_MS = 300;

	// svelte-ignore state_referenced_locally
	let form = $state<BillFormState>($state.snapshot(initial));
	let filter = $state('');
	let remind = $state(false);
	let preview = $state<Schemas['SplitPreview'] | null>(null);
	let busy = $state(false);
	let message = $state<string | null>(null);

	const draft = $derived(toDraft(form, creditorId));
	const sum = $derived(form.split === 'exact' ? exactTotal(form) : undefined);
	const selected = $derived(form.rows.filter((r) => r.selected));
	const others = $derived(
		form.rows.filter(
			(r) => !r.selected && (filter === '' || fold(r.user.display_name).includes(fold(filter)))
		)
	);
	const previewById = $derived(
		new Map((preview?.shares ?? []).map((s) => [s.user_id, s.amount_vnd]))
	);

	/** Back to equal with no total yet: start from what the exact amounts added up to. */
	function setSplit(split: SplitMode): void {
		const carry = split === 'equal' && form.total === '' && sum !== undefined && sum > 0;
		form = { ...form, split, total: carry ? typedVnd(String(sum)) : form.total };
	}

	function update(id: string, patch: Partial<BillRow>): void {
		form = { ...form, rows: form.rows.map((r) => (r.user.id === id ? { ...r, ...patch } : r)) };
	}

	// Live preview (C1): the server's split is the truth (largest remainder, SPEC §4); stale replies
	// are dropped by sequence number.
	let seq = 0;
	$effect(() => {
		const body = draft;
		const mine = ++seq;
		if (body === null) {
			preview = null;
			return;
		}
		const timer = setTimeout(() => {
			unwrap(api.POST('/bills/preview', { body })).then(
				(p) => {
					if (mine === seq) preview = p;
				},
				() => {
					if (mine === seq) preview = null;
				}
			);
		}, PREVIEW_DELAY_MS);
		return () => clearTimeout(timer);
	});

	async function submit(e: SubmitEvent): Promise<void> {
		e.preventDefault();
		if (draft === null) return;
		busy = true;
		message = null;
		try {
			await onsubmit(draft, withRemind && remind);
		} catch (err: unknown) {
			message = errorMessage(err);
		} finally {
			busy = false;
		}
	}
</script>

{#snippet person(r: BillRow)}
	<li class:on={r.selected}>
		<label class="who">
			<input
				type="checkbox"
				checked={r.selected}
				onchange={(e) => update(r.user.id, { selected: e.currentTarget.checked })}
			/>
			<span>{r.user.display_name}{r.user.id === creditorId ? ' (bạn)' : ''}</span>
		</label>
		{#if r.selected && form.split === 'equal'}
			<div class="units" role="group" aria-label="Số suất của {r.user.display_name}">
				<button
					type="button"
					aria-label="Bớt"
					disabled={r.units <= 1}
					onclick={() => update(r.user.id, { units: r.units - 1 })}
				>
					<Minus size={18} strokeWidth={2.25} aria-hidden="true" />
				</button>
				<span>{r.units}</span>
				<button
					type="button"
					aria-label="Thêm"
					disabled={r.units >= BILL_LIMITS.units}
					onclick={() => update(r.user.id, { units: r.units + 1 })}
				>
					<Plus size={18} strokeWidth={2.25} aria-hidden="true" />
				</button>
			</div>
			<span class="share">
				{previewById.has(r.user.id) ? formatVnd(previewById.get(r.user.id) as number) : '…'}
			</span>
		{:else if r.selected}
			<MoneyInput
				class="amount"
				placeholder="0"
				aria-label="Số tiền của {r.user.display_name}"
				bind:value={() => r.amount, (amount: string) => update(r.user.id, { amount })}
			/>
		{/if}
	</li>
{/snippet}

<form onsubmit={submit}>
	<label for="bill-title">Tên</label>
	<input
		id="bill-title"
		type="text"
		required
		maxlength={BILL_LIMITS.title}
		placeholder="Tiền sân thứ Bảy"
		bind:value={form.title}
	/>

	<Chips name="split" legend="Cách chia" options={SPLITS} bind:value={() => form.split, setSplit} />

	{#if form.split === 'equal'}
		<label for="bill-total">Tổng tiền (₫)</label>
		<MoneyInput
			id="bill-total"
			required
			placeholder="300.000"
			aria-describedby="bill-total-hint"
			bind:value={() => form.total, (total: string) => (form = { ...form, total })}
		/>
		<p id="bill-total-hint" class="hint">Gõ 300k cũng được.</p>
	{/if}

	<fieldset class="people">
		<legend>Người trả ({selected.length})</legend>
		<ul>
			{#each selected as r (r.user.id)}{@render person(r)}{/each}
		</ul>
		{#if form.split === 'equal' && preview !== null && preview.creditor_residue_vnd > 0}
			<p class="hint">Bạn chịu phần lẻ {formatVnd(preview.creditor_residue_vnd)}.</p>
		{/if}
		{#if form.split === 'exact'}
			<p class="sum" role="status">
				Tổng tiền: <strong>{sum !== undefined && sum > 0 ? formatVnd(sum) : '—'}</strong>
			</p>
		{/if}
		<label for="bill-filter" class="sr-only">Tìm người</label>
		<input id="bill-filter" type="search" placeholder="Tìm người để thêm…" bind:value={filter} />
		<ul>
			{#each others as r (r.user.id)}{@render person(r)}{/each}
		</ul>
	</fieldset>

	{#if withRemind}
		<label class="who remind">
			<input type="checkbox" aria-describedby="bill-remind-hint" bind:checked={remind} />
			<span>Gửi email nhắc</span>
		</label>
		<p id="bill-remind-hint" class="hint">
			Mỗi người nợ nhận một email với số tiền của họ và đường dẫn tới hoá đơn. Chỉ gửi một lần, lúc
			tạo.
		</p>
	{/if}

	<button type="submit" class="primary" disabled={busy || draft === null}>
		{busy ? 'Đang lưu…' : submitLabel}
	</button>
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</form>

<style>
	.hint {
		margin: calc(-1 * var(--space-2)) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.sum {
		margin: 0;
		display: flex;
		justify-content: space-between;
		font-variant-numeric: tabular-nums;
	}
	.people {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
		margin: 0;
		padding: 0;
		border: 0;
	}
	legend {
		margin-bottom: var(--space-2);
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		min-height: 52px;
		border-top: 1px solid var(--c-line);
	}
	li.on {
		font-weight: 600;
	}
	.who {
		color: var(--c-ink);
		font-size: var(--text-base);
		font-weight: inherit;
		display: flex;
		flex: 1;
		align-items: center;
		gap: var(--space-3);
		min-height: var(--tap);
		min-width: 0;
		cursor: pointer;
	}
	.remind {
		flex: none;
		font-weight: 600;
	}
	.who input {
		width: 22px;
		height: 22px;
		accent-color: var(--c-court);
	}
	.units {
		display: flex;
		align-items: center;
		gap: var(--space-1);
	}
	.units button {
		display: grid;
		place-items: center;
		width: 36px;
		height: 36px;
		padding: 0;
		border: 0;
		border-radius: 999px;
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.units span {
		min-width: 1.5ch;
		text-align: center;
	}
	.share {
		min-width: 6.5rem;
		text-align: right;
		font-variant-numeric: tabular-nums;
	}
	li :global(.amount) {
		width: 8.5rem;
		text-align: right;
	}
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
	}
</style>
