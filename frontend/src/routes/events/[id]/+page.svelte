<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Roster from '#lib/components/Roster.svelte';
	import RsvpPanel from '#lib/components/RsvpPanel.svelte';
	import { eventShareText, openSpots } from '#lib/eventShare.js';
	import { dayKey, formatDayKey, formatTime } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// Mutations return the updated Event; keep it locally instead of refetching.
	let event = $derived(data.event);

	const isHost = $derived(event.host.id === data.meId);
	const cancelled = $derived(event.cancelled_at !== null);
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

	const path = $derived({ params: { path: { id: event.id } } });

	// B2: copy +7 days with an empty roster; the caller becomes host.
	const repeat = (): Promise<void> =>
		run(async () => {
			const copy = await unwrap(api.POST('/events/{id}/repeat', path));
			await goto(`/events/${copy.id}`);
		});

	const cancel = (): Promise<void> =>
		run(async () => {
			event = await unwrap(api.POST('/events/{id}/cancel', path));
			confirmCancel = false;
		});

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
		<p class="activity">{event.activity}</p>
		<h1>{event.title}</h1>
		<p class="when">
			<time datetime={event.starts_at}>
				{formatDayKey(dayKey(event.starts_at))} · <strong>{formatTime(event.starts_at)}</strong>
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
		<button type="button" class="secondary" disabled={busy} onclick={repeat}>
			Lặp lại tuần sau
		</button>
		{#if isHost && !cancelled}
			<a class="secondary" href="/events/{event.id}/edit">Sửa</a>
		{/if}
	</nav>
	{#if shared}<p class="notice" role="status">{shared}</p>{/if}

	{#if isHost && !cancelled}
		{#if confirmCancel}
			<div class="confirm">
				<p>Huỷ sự kiện này? Mọi người vẫn thấy nó, được đánh dấu đã huỷ.</p>
				<div class="pair">
					<button
						type="button"
						class="secondary"
						disabled={busy}
						onclick={() => (confirmCancel = false)}
					>
						Thôi
					</button>
					<button type="button" class="danger" disabled={busy} onclick={cancel}>Huỷ sự kiện</button>
				</div>
			</div>
		{:else}
			<button type="button" class="link danger-link" onclick={() => (confirmCancel = true)}>
				Huỷ sự kiện…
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
		background: #fee2e2;
		color: #b91c1c;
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
		color: #b91c1c;
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: var(--space-2);
	}
	.danger-link {
		align-self: flex-start;
		color: #b91c1c;
	}
</style>
