<script lang="ts">
	import Chips from './Chips.svelte';
	import { errorMessage } from '#lib/api/messages.js';
	import {
		LIMITS,
		draftValid,
		endsNextDay,
		parseCapacity,
		type EventDraft,
		type RepeatWeeks
	} from '#lib/eventForm.js';

	interface Props {
		initial: EventDraft;
		submitLabel: string;
		/** Create only (B1): weekly copies. */
		withRepeat?: boolean;
		/** Edit: disable save until something changed. */
		isDirty?: (draft: EventDraft) => boolean;
		onsubmit: (draft: EventDraft, repeatWeeks: RepeatWeeks) => Promise<void>;
	}

	let { initial, submitLabel, withRepeat = false, isDirty, onsubmit }: Props = $props();

	// The form owns its draft from here on.
	// svelte-ignore state_referenced_locally
	let draft = $state<EventDraft>({ ...initial });
	let repeat = $state<RepeatWeeks>(0);
	let busy = $state(false);
	let message = $state<string | null>(null);

	const capacityBad = $derived(parseCapacity(draft.capacity) === undefined);
	const canSubmit = $derived(draftValid(draft) && (isDirty?.(draft) ?? true));
	// svelte-ignore state_referenced_locally
	const moreOpen = initial.notes !== '' || initial.activity !== 'Cầu lông';

	const REPEATS: readonly { value: RepeatWeeks; label: string }[] = [
		{ value: 0, label: 'Không' },
		{ value: 4, label: '4 tuần' },
		{ value: 8, label: '8 tuần' },
		{ value: 12, label: '12 tuần' }
	];

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		busy = true;
		message = null;
		try {
			await onsubmit($state.snapshot(draft), repeat);
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit}>
	<label for="ev-title">Tên</label>
	<input
		id="ev-title"
		type="text"
		required
		maxlength={LIMITS.title}
		placeholder="Cầu lông tối thứ Bảy"
		bind:value={draft.title}
	/>

	<div class="pair">
		<div class="col">
			<label for="ev-date">Ngày</label>
			<input id="ev-date" type="date" required bind:value={draft.date} />
		</div>
		<div class="col">
			<label for="ev-time">Giờ</label>
			<input id="ev-time" type="time" required step="300" bind:value={draft.time} />
		</div>
	</div>

	<label for="ev-location">Địa điểm</label>
	<input
		id="ev-location"
		type="text"
		required
		maxlength={LIMITS.location}
		placeholder="Sân Tao Đàn"
		bind:value={draft.location}
	/>

	<!-- The two optional fields share a row, so the form still fits one phone screen (B1); a third
	     native date/time input next to Ngày and Giờ would not fit 360 px (F12). -->
	<div class="pair">
		<div class="col">
			<label for="ev-end">Kết thúc (nếu có)</label>
			<input id="ev-end" type="time" step="300" bind:value={draft.endTime} />
		</div>
		<div class="col">
			<label for="ev-capacity">Số chỗ (cả khách)</label>
			<input
				id="ev-capacity"
				type="text"
				inputmode="numeric"
				pattern="[0-9]*"
				placeholder="Không giới hạn"
				aria-invalid={capacityBad}
				bind:value={draft.capacity}
			/>
		</div>
	</div>
	{#if draft.endTime !== ''}
		<p class="end-row">
			<span>{endsNextDay(draft.time, draft.endTime) ? 'Kết thúc vào hôm sau.' : ''}</span>
			<!-- A native time input has no reliable way to be emptied on every phone. -->
			<button type="button" class="link" onclick={() => (draft = { ...draft, endTime: '' })}>
				Bỏ giờ kết thúc
			</button>
		</p>
	{/if}
	{#if capacityBad}<p class="hint bad">Số chỗ từ 1 đến {LIMITS.capacity}.</p>{/if}

	{#if withRepeat}
		<Chips name="repeat" legend="Lặp lại hằng tuần" options={REPEATS} bind:value={repeat} />
		{#if repeat > 0}
			<p class="hint">
				Tạo thêm {repeat} buổi, mỗi buổi cách 7 ngày, cùng giờ. Khi sửa hoặc huỷ, bạn chọn chỉ một buổi
				hay cả các buổi sau.
			</p>
		{/if}
	{/if}

	<details open={moreOpen}>
		<summary>Thêm chi tiết</summary>
		<label for="ev-activity">Môn</label>
		<input
			id="ev-activity"
			type="text"
			required
			maxlength={LIMITS.activity}
			bind:value={draft.activity}
		/>
		<label for="ev-notes">Ghi chú</label>
		<textarea id="ev-notes" rows="3" maxlength={LIMITS.notes} bind:value={draft.notes}></textarea>
	</details>

	<button type="submit" class="primary" disabled={busy || !canSubmit}>
		{busy ? 'Đang lưu…' : submitLabel}
	</button>
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</form>

<style>
	input[type='date'],
	input[type='time'],
	textarea {
		min-height: 52px;
		width: 100%;
		min-width: 0;
		padding: var(--space-2) var(--space-3);
		border: 2px solid var(--c-line);
		border-radius: var(--radius-sm);
		background: var(--c-surface);
		color: var(--c-ink);
		font: inherit;
		font-size: var(--text-lg);
	}
	textarea {
		resize: vertical;
	}
	/* --text-base (>= 16px, no iOS focus zoom) so "07:00 PM" and its picker icon fit half of 360 px. */
	input[type='date'],
	input[type='time'],
	textarea {
		font-size: var(--text-base);
	}
	/* iOS WebKit draws native date/time inputs as inline-flex controls sized by their value, which
	   ignores width: 100% and centres the text (FINDINGS F12). Without the native appearance they
	   size like any other input; min-height above keeps an empty one from collapsing. */
	input[type='date'],
	input[type='time'] {
		display: block;
		box-sizing: border-box;
		max-width: 100%;
		-webkit-appearance: none;
		appearance: none;
	}
	input::-webkit-date-and-time-value {
		text-align: start;
	}
	textarea:focus {
		border-color: var(--c-court);
		outline: none;
	}
	[aria-invalid='true'] {
		border-color: var(--c-owe);
	}
	.pair {
		display: grid;
		/* minmax(0, …): a native date/time input's intrinsic width (Chromium: ~220 px) must not
		   widen the grid past a 360 px screen. */
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: var(--space-3);
	}
	.col {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.end-row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		margin: calc(-1 * var(--space-2)) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.hint {
		margin: var(--space-2) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.hint.bad {
		margin: 0;
		color: var(--c-owe);
	}
	details {
		display: flex;
		flex-direction: column;
	}
	details[open] {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	summary {
		min-height: var(--tap);
		display: flex;
		align-items: center;
		color: var(--c-court);
		font-weight: 600;
		cursor: pointer;
	}
</style>
