<script lang="ts">
	import { errorMessage } from '#lib/api/messages.js';
	import {
		LIMITS,
		draftValid,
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

	<label for="ev-capacity">Số chỗ (người + khách, bỏ trống = không giới hạn)</label>
	<input
		id="ev-capacity"
		type="text"
		inputmode="numeric"
		pattern="[0-9]*"
		aria-invalid={capacityBad}
		bind:value={draft.capacity}
	/>
	{#if capacityBad}<p class="hint bad">Từ 1 đến {LIMITS.capacity}.</p>{/if}

	{#if withRepeat}
		<fieldset>
			<legend>Lặp lại hằng tuần</legend>
			<div class="chips">
				{#each REPEATS as r (r.value)}
					<label class="chip">
						<input type="radio" name="repeat" value={r.value} bind:group={repeat} />
						{r.label}
					</label>
				{/each}
			</div>
			{#if repeat > 0}
				<p class="hint">
					Tạo thêm {repeat} buổi, mỗi buổi cách 7 ngày, cùng giờ. Mỗi buổi sửa/huỷ riêng.
				</p>
			{/if}
		</fieldset>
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
		font-size: var(--text-base);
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
		grid-template-columns: 1.3fr 1fr;
		gap: var(--space-3);
	}
	.col {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	fieldset {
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
	.chips {
		display: grid;
		grid-template-columns: repeat(4, 1fr);
		gap: var(--space-2);
	}
	.chip {
		position: relative;
		display: grid;
		place-items: center;
		min-height: var(--tap);
		border-radius: 999px;
		box-shadow: inset 0 0 0 2px var(--c-line);
		background: var(--c-surface);
		color: var(--c-ink);
		font-weight: 600;
		cursor: pointer;
	}
	.chip input {
		position: absolute;
		opacity: 0;
		pointer-events: none;
	}
	.chip:has(input:checked) {
		background: var(--c-court);
		box-shadow: none;
		color: #fff;
	}
	.chip:has(input:focus-visible) {
		outline: 3px solid var(--c-court);
		outline-offset: 2px;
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
