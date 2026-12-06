<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, unwrap } from '#lib/api/client.js';
	import EventForm from '#lib/components/EventForm.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { blankDraft, draftToFields, type EventDraft, type RepeatWeeks } from '#lib/eventForm.js';
	import { dayKey } from '#lib/format.js';

	const initial = blankDraft(dayKey(new Date()));

	async function create(draft: EventDraft, repeatWeeks: RepeatWeeks): Promise<void> {
		const event = await unwrap(
			api.POST('/events', { body: { ...draftToFields(draft), repeat_weeks: repeatWeeks } })
		);
		await goto(`/events/${event.id}`, { replaceState: true });
	}
</script>

<svelte:head>
	<title>Tạo sự kiện · SNC</title>
</svelte:head>

<PageHeader title="Tạo sự kiện" />

<main>
	<EventForm {initial} submitLabel="Tạo sự kiện" withRepeat onsubmit={create} />
</main>

<style>
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
</style>
