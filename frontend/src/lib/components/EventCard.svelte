<script lang="ts">
	import type { Schemas } from '#lib/api/client.js';
	import { spotsLabel } from '#lib/events.js';
	import { formatTime } from '#lib/format.js';

	interface Props {
		event: Schemas['EventSummary'];
	}

	let { event }: Props = $props();

	const cancelled = $derived(event.cancelled_at !== null);
	const rsvp = $derived(event.my_rsvp?.status);
</script>

<a class="event" class:cancelled href="/events/{event.id}">
	<time datetime={event.starts_at}>{formatTime(event.starts_at)}</time>
	<div class="body">
		<span class="title">{event.title}</span>
		<span class="meta">{event.activity} · {event.location}</span>
	</div>
	<div class="side">
		{#if cancelled}
			<span class="tag off">Đã huỷ</span>
		{:else if rsvp === 'going'}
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
		font-weight: 800;
		font-size: var(--text-lg);
		color: var(--c-court);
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
	.off {
		background: var(--c-line);
		color: var(--c-ink-soft);
	}
	.cancelled {
		border-left-color: var(--c-muted);
	}
	.cancelled .title {
		text-decoration: line-through;
		color: var(--c-ink-soft);
	}
	.cancelled time {
		color: var(--c-muted);
	}
</style>
