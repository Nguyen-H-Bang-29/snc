<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import EditButton from '#lib/components/EditButton.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RepeatSheet from '#lib/components/RepeatSheet.svelte';
	import ScopeSheet from '#lib/components/ScopeSheet.svelte';
	import { scopeQuery, type EditScope } from '#lib/eventScope.js';
	import Roster from '#lib/components/Roster.svelte';
	import RsvpPanel from '#lib/components/RsvpPanel.svelte';
	import { eventShareText, openSpots } from '#lib/eventShare.js';
	import { activeRsvp } from '#lib/rsvp.js';
	import { dayKey, formatDayKey, formatTimeRange } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// Mutations return the updated Event; keep it locally instead of refetching.
	let event = $derived(data.event);

	const isHost = $derived(event.host.id === data.meId);
	/** B10 (v0.21): the host, or anyone going. The waitlist did not play, so it cannot bill. */
	const canBill = $derived(isHost || activeRsvp(event.my_rsvp)?.status === 'going');
	const cancelled = $derived(event.cancelled_at !== null);
	/** SPEC v0.14: edits and cancels of a series first ask "this" or "this and following" (B9). */
	const inSeries = $derived(event.series_id !== null);
	let scopeSheet = $state(false);
	let repeatSheet = $state(false);
	const spots = $derived(openSpots(event));
	const mapsUrl = $derived(
		`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(event.location)}`
	);

	let busy = $state(false);
	let confirmCancel = $state(false);
	let message = $state<string | null>(null);
	let shared = $state<string | null>(null);

	async function run(action: () => Promise<void>): Promise<void> {
		busy = true;
		message = null;
		try {
			await action();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	// B2 (v0.15): append n weekly copies after the series' last open occurrence; go to the first.
	const repeat = (weeks: number): Promise<void> =>
		run(async () => {
			let copy;
			try {
				copy = await unwrap(
					api.POST('/events/{id}/repeat', { params: { path: { id: event.id } }, body: { weeks } })
				);
			} finally {
				repeatSheet = false; // an error shows on the page, under the actions
			}
			await goto(`/events/${copy.id}`);
		});

	const cancel = (scope: EditScope): Promise<void> =>
		run(async () => {
			event = await unwrap(
				api.POST('/events/{id}/cancel', {
					params: { path: { id: event.id }, query: scopeQuery(scope) }
				})
			);
			confirmCancel = false;
		});

	async function editWithScope(scope: EditScope): Promise<void> {
		scopeSheet = false;
		await goto(`/events/${event.id}/edit${scope === 'following' ? '?scope=following' : ''}`);
	}

	// B7: native share sheet (Zalo/Messenger) when available, else clipboard.
	async function share(): Promise<void> {
		shared = null;
		const text = eventShareText(event, `${page.url.origin}/events/${event.id}`);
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
			shared = 'Đã sao chép, dán vào nhóm chat.';
		} catch {
			shared = 'Không sao chép được.';
		}
	}
</script>

<svelte:head>
	<title>{event.title} · SNC</title>
</svelte:head>

<PageHeader title="Sự kiện" level="p" />

<main>
	<header class="hero" class:cancelled>
		{#if cancelled}<p class="banner">Đã huỷ</p>{/if}
		<p class="activity">{event.activity}{inSeries ? ' · Hằng tuần' : ''}</p>
		<div class="title-row">
			<h1>{event.title}</h1>
			{#if isHost && !cancelled}
				{#if inSeries}
					<EditButton
						label="Sửa sự kiện"
						expanded={scopeSheet}
						onclick={() => (scopeSheet = true)}
					/>
				{:else}
					<EditButton label="Sửa sự kiện" href="/events/{event.id}/edit" />
				{/if}
			{/if}
		</div>
		<p class="when">
			<time datetime={event.starts_at}>
				{formatDayKey(dayKey(event.starts_at))} ·
				<strong>{formatTimeRange(event.starts_at, event.ends_at)}</strong>
			</time>
		</p>
		<a class="where" href={mapsUrl} target="_blank" rel="noopener noreferrer">{event.location}</a>
		<p class="host">Tổ chức: {event.host.display_name}</p>
	</header>

	<section class="card count" aria-label="Số chỗ">
		<p>
			<strong>{event.going_units}</strong>{event.capacity === null ? '' : `/${event.capacity}`} người
			{#if spots !== null}<span class="muted">· còn {spots} chỗ</span>{/if}
			{#if event.waitlist_count > 0}<span class="wait">· {event.waitlist_count} chờ</span>{/if}
		</p>
		<RsvpPanel {event} meId={data.meId} onchanged={(e: Schemas['Event']) => (event = e)} />
	</section>

	{#if event.notes}
		<section class="card notes">
			<h2>Ghi chú</h2>
			<p>{event.notes}</p>
		</section>
	{/if}

	<section class="card" aria-labelledby="roster-heading">
		<h2 id="roster-heading">Danh sách</h2>
		<Roster roster={event.roster} meId={data.meId} hostId={event.host.id} />
	</section>

	<nav class="actions" aria-label="Thao tác">
		<button type="button" class="secondary" onclick={share}>Chia sẻ</button>
		<a class="secondary" href="/api/events/{event.id}/ics" download data-sveltekit-reload>
			Thêm vào lịch
		</a>
		<button type="button" class="secondary" disabled={busy} onclick={() => (repeatSheet = true)}>
			Lặp lại…
		</button>
		{#if canBill}
			<!-- B10: bill prefilled with the going roster; whoever creates it is the creditor. -->
			<a class="secondary" href="/bills/new?event={event.id}">Tạo hoá đơn</a>
		{/if}
	</nav>
	{#if shared}<p class="notice" role="status">{shared}</p>{/if}

	{#if isHost && !cancelled}
		{#if confirmCancel}
			<div class="confirm">
				<p>
					Huỷ {inSeries ? 'sự kiện lặp lại' : 'sự kiện này'}? Mọi người vẫn thấy nó, được đánh dấu
					đã huỷ.
				</p>
				{#if inSeries}
					<div class="stack">
						<button type="button" class="danger" disabled={busy} onclick={() => cancel('this')}>
							Chỉ buổi này
						</button>
						<button
							type="button"
							class="danger outline"
							disabled={busy}
							onclick={() => cancel('following')}
						>
							Buổi này và các buổi sau
						</button>
						<button
							type="button"
							class="link"
							disabled={busy}
							onclick={() => (confirmCancel = false)}
						>
							Thôi
						</button>
					</div>
				{:else}
					<div class="pair">
						<button
							type="button"
							class="secondary"
							disabled={busy}
							onclick={() => (confirmCancel = false)}
						>
							Thôi
						</button>
						<button type="button" class="danger" disabled={busy} onclick={() => cancel('this')}>
							Huỷ sự kiện
						</button>
					</div>
				{/if}
			</div>
		{:else}
			<button type="button" class="link danger-link" onclick={() => (confirmCancel = true)}>
				Huỷ sự kiện…
			</button>
		{/if}
	{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</main>

<RepeatSheet
	open={repeatSheet}
	{inSeries}
	{busy}
	onconfirm={repeat}
	onclose={() => (repeatSheet = false)}
/>

<ScopeSheet
	open={scopeSheet}
	title="Sửa sự kiện lặp lại"
	onchoose={editWithScope}
	onclose={() => (scopeSheet = false)}
/>

<style>
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.hero p,
	.hero h1 {
		margin: 0;
	}
	.hero {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}
	.banner {
		align-self: flex-start;
		padding: 2px var(--space-3);
		border-radius: 999px;
		background: var(--c-danger-soft);
		color: var(--c-danger);
		font-weight: 800;
		font-size: var(--text-sm);
	}
	.activity {
		font-size: var(--text-xs);
		font-weight: 700;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--c-court);
	}
	h1 {
		font-size: var(--text-hero);
		font-weight: 800;
		line-height: 1.1;
		letter-spacing: -0.02em;
	}
	.cancelled h1 {
		text-decoration: line-through;
		color: var(--c-ink-soft);
	}
	.when {
		font-size: var(--text-lg);
	}
	.when strong {
		color: var(--c-court);
	}
	.where {
		align-self: flex-start;
		font-weight: 600;
		color: var(--c-court);
	}
	.host {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.count {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.count > p {
		margin: 0;
		font-size: var(--text-lg);
	}
	.count strong {
		font-size: var(--text-hero);
		font-weight: 800;
	}
	.muted {
		color: var(--c-ink-soft);
		font-size: var(--text-base);
	}
	.wait {
		color: var(--c-owe);
		font-size: var(--text-base);
		font-weight: 700;
	}
	h2 {
		margin: 0 0 var(--space-2);
		font-size: var(--text-base);
		font-weight: 800;
	}
	.notes p {
		margin: 0;
		white-space: pre-line;
	}
	.actions {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: var(--space-2);
	}
	/* An odd last action spans the row instead of leaving a hole. */
	.actions > :last-child:nth-child(odd) {
		grid-column: span 2;
	}
	.title-row {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
		gap: var(--space-3);
	}
	.actions a {
		display: grid;
		place-items: center;
		text-decoration: none;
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
	.stack {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	.stack .link {
		align-self: center;
		min-height: var(--tap);
	}
	.outline {
		background: transparent;
		box-shadow: inset 0 0 0 2px var(--c-danger);
		color: var(--c-danger);
	}
	.danger-link {
		align-self: flex-start;
		color: var(--c-danger);
	}
</style>
