<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import EventForm from '#lib/components/EventForm.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { draftFromEvent, draftValid, eventPatch, type EventDraft } from '#lib/eventForm.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const event = $derived(data.event);

	const dirty = (d: EventDraft): boolean =>
		draftValid(d) && Object.keys(eventPatch(event, d)).length > 0;

	async function save(d: EventDraft): Promise<void> {
		// openapi-typescript renders EventPatch's allOf + empty {minProperties: 1} as
		// EventFields & {[k: string]: undefined}; the wire shape is just Partial<EventFields>.
		const body = eventPatch(event, d) as Schemas['EventPatch'];
		await unwrap(api.PATCH('/events/{id}', { params: { path: { id: event.id } }, body }));
		await goto(`/events/${event.id}`, { replaceState: true, invalidateAll: true });
	}
</script>

<svelte:head>
	<title>Sửa sự kiện · SNC</title>
</svelte:head>

<PageHeader title="Sửa sự kiện" back="/events/{event.id}" />

<main>
	<EventForm initial={draftFromEvent(event)} submitLabel="Lưu" isDirty={dirty} onsubmit={save} />
	<p class="note">Giảm số chỗ không đẩy ai ra; chỉ chặn người mới cho tới khi có chỗ.</p>
</main>

<style>
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.note {
		margin: var(--space-3) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
</style>
