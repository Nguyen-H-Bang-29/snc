<script lang="ts">
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { openSpots } from '#lib/eventShare.js';
	import { activeRsvp } from '#lib/rsvp.js';

	type Event = Schemas['Event'];

	/** RsvpPut.guests maximum. */
	const MAX_GUESTS = 20;

	interface Props {
		event: Event;
		meId: string;
		onchanged: (event: Event) => void;
	}

	let { event, meId, onchanged }: Props = $props();

	let busy = $state(false);
	let message = $state<string | null>(null);

	const mine = $derived(activeRsvp(event.my_rsvp));
	const spots = $derived(openSpots(event));
	const queuePos = $derived(
		event.roster.filter((r) => r.status === 'waitlist').findIndex((r) => r.user.id === meId) + 1
	);
	const path = $derived({ params: { path: { id: event.id } } });

	async function act(call: () => Promise<Event>): Promise<void> {
		busy = true;
		message = null;
		try {
			onchanged(await call());
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	// B3: Join/Leave are one tap, no confirm.
	const join = (): Promise<void> =>
		act(() => unwrap(api.PUT('/events/{id}/rsvp', { ...path, body: { guests: 0 } })));
	const leave = (): Promise<void> => act(() => unwrap(api.DELETE('/events/{id}/rsvp', path)));
	const setGuests = (guests: number): Promise<void> =>
		act(() => unwrap(api.PUT('/events/{id}/rsvp', { ...path, body: { guests } })));
</script>

<section class="rsvp" aria-label="Tham gia">
	{#if event.cancelled_at !== null}
		<p class="state off">Sự kiện đã bị huỷ.</p>
	{:else if mine === null}
		<button type="button" class="primary join" disabled={busy} onclick={join}>
			{spots === 0 ? 'Vào danh sách chờ' : 'Tham gia'}
		</button>
	{:else}
		<div class="state-row">
			{#if mine.status === 'going'}
				<p class="state in">Bạn đã tham gia</p>
			{:else}
				<p class="state wait">Bạn đang chờ chỗ · thứ {queuePos}</p>
			{/if}
			<button type="button" class="secondary leave" disabled={busy} onclick={leave}>Rời</button>
		</div>

		<!-- B5: one tap per guest. -->
		<div class="stepper" role="group" aria-label="Khách đi cùng">
			<span class="label">Khách đi cùng</span>
			<button
				type="button"
				aria-label="Bớt một khách"
				disabled={busy || mine.guests === 0}
				onclick={() => setGuests(mine.guests - 1)}
			>
				<Minus size={18} strokeWidth={2.25} aria-hidden="true" />
			</button>
			<output aria-live="polite">{mine.guests}</output>
			<button
				type="button"
				aria-label="Thêm một khách"
				disabled={busy || mine.guests >= MAX_GUESTS}
				onclick={() => setGuests(mine.guests + 1)}
			>
				<Plus size={18} strokeWidth={2.25} aria-hidden="true" />
			</button>
		</div>
	{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</section>

<style>
	.rsvp {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.join {
		width: 100%;
		min-height: 56px;
		font-size: var(--text-lg);
	}
	.state-row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
	}
	.state {
		margin: 0;
		font-weight: 800;
	}
	.in {
		color: var(--c-court);
	}
	.wait {
		color: var(--c-owe);
	}
	.off {
		color: var(--c-ink-soft);
	}
	.leave {
		min-height: var(--tap);
	}
	.stepper {
		display: grid;
		grid-template-columns: 1fr var(--tap) 2.5rem var(--tap);
		align-items: center;
		gap: var(--space-2);
	}
	.label {
		color: var(--c-ink-soft);
		font-weight: 600;
	}
	.stepper button {
		display: grid;
		place-items: center;
		width: var(--tap);
		height: var(--tap);
		padding: 0;
		border: 0;
		border-radius: 50%;
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.stepper button:disabled {
		opacity: 0.4;
	}
	output {
		text-align: center;
		font-size: var(--text-lg);
		font-weight: 800;
	}
</style>
