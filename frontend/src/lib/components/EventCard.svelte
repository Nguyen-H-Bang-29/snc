<script lang="ts">
	import type { Schemas } from '#lib/api/client.js';
	import { spotsLabel } from '#lib/events.js';
	import { formatTime } from '#lib/format.js';

	interface Props {
		event: Schemas['EventSummary'];
	}

	let { event }: Props = $props();

	const rsvp = $derived(event.my_rsvp?.status);
	/** Absent from a server older than openapi 0.22. */
	const end = $derived((event as { ends_at?: string | null }).ends_at ?? null);
</script>

<a class="event" href="/events/{event.id}">
	<!-- The end sits under the start: a full "19:00–21:00" at this size would squeeze the title at 360 px. -->
	<time datetime={event.starts_at}>
		{formatTime(event.starts_at)}{#if end !== null}<span class="end">–{formatTime(end)}</span>{/if}
	</time>
	<div class="body">
		<span class="title">{event.title}</span>
		<span class="meta">{event.activity} · {event.location}</span>
	</div>
	<div class="side">
		{#if rsvp === 'going'}
			<span class="tag in">Đã tham gia</span>
		{:else if rsvp === 'waitlist'}
			<span class="tag wait">Chờ chỗ</span>
		{/if}
		<span class="spots" aria-label="Số người tham gia">
			{spotsLabel(event.going_units, event.capacity)}
		</span>
	</div>
</a>

<style>
	.event {
		display: grid;
		grid-template-columns: auto 1fr auto;
		gap: var(--space-3);
		align-items: center;
		min-height: 64px;
		padding: var(--space-3);
		background: var(--c-surface);
		border-radius: var(--radius-sm);
		border-left: 4px solid var(--c-court);
		text-decoration: none;
	}
	.event:active {
		background: var(--c-court-soft);
	}
	time {
		display: flex;
		flex-direction: column;
		font-weight: 800;
		font-size: var(--text-lg);
		line-height: 1.15;
		color: var(--c-court);
	}
	.end {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	.body {
		display: flex;
		flex-direction: column;
		min-width: 0;
	}
	.title {
		font-weight: 700;
	}
	.meta {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.side {
		display: flex;
		flex-direction: column;
		align-items: flex-end;
		gap: var(--space-1);
	}
	.spots {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.tag {
		font-size: var(--text-xs);
		font-weight: 700;
		padding: 2px var(--space-2);
		border-radius: 999px;
	}
	.in {
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.wait {
		background: var(--c-owe-soft);
		color: var(--c-owe);
	}
</style>
