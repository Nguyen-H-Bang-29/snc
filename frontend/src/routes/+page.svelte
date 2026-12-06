<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import DebtCard from '#lib/components/DebtCard.svelte';
	import EventCard from '#lib/components/EventCard.svelte';
	import MonthCalendar from '#lib/components/MonthCalendar.svelte';
	import { addMonths, compareMonths, monthOfKey, type YearMonth } from '#lib/calendar.js';
	import { groupByDay, recentEvents } from '#lib/events.js';
	import { dayKey, formatDayKey } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const today = dayKey(new Date());
	const thisMonth = monthOfKey(today);

	let month = $state<YearMonth>(thisMonth);
	let selected = $state<string | null>(null);

	// Today's started games are still "upcoming"; earlier ones come from the past scope.
	const recent = $derived(
		recentEvents(
			[...(data.events.ok ? data.events.data : []), ...(data.past.ok ? data.past.data : [])],
			new Date()
		)
	);
	const groups = $derived(data.events.ok ? groupByDay(data.events.data) : []);
	const marked = $derived(new Set(groups.map((g) => g.key)));
	const visible = $derived(selected === null ? groups : groups.filter((g) => g.key === selected));

	function changeMonth(delta: -1 | 1): void {
		month = addMonths(month, delta);
		selected = null;
	}
</script>

<svelte:head>
	<title>SNC</title>
</svelte:head>

<header class="top">
	<p class="hello">Chào, <strong>{data.me.display_name}</strong></p>
	<a class="me" href="/me" aria-label="Tài khoản">{data.me.display_name.charAt(0).toUpperCase()}</a>
</header>

<main>
	<nav class="create" aria-label="Tạo mới">
		<a href="/events/new"><Plus size={20} strokeWidth={2.25} aria-hidden="true" /> Sự kiện</a>
		<a href="/bills/new"><Plus size={20} strokeWidth={2.25} aria-hidden="true" /> Hoá đơn</a>
	</nav>

	{#if data.balances.ok}
		<DebtCard balances={data.balances.data} />
	{:else}
		<p class="unavailable" role="status">Chưa tải được công nợ.</p>
	{/if}

	{#if recent.length > 0}
		<section aria-labelledby="recent-heading">
			<h2 id="recent-heading" class="recent-h">Vừa diễn ra</h2>
			<ul>
				{#each recent as event (event.id)}
					<li><EventCard {event} /></li>
				{/each}
			</ul>
		</section>
	{/if}

	<MonthCalendar
		{month}
		{today}
		{marked}
		{selected}
		canPrev={compareMonths(month, thisMonth) > 0}
		onselect={(key: string | null) => (selected = key)}
		onmonth={changeMonth}
	/>

	<section class="events" aria-labelledby="events-heading">
		<div class="events-head">
			<h2 id="events-heading">{selected === null ? 'Sắp diễn ra' : formatDayKey(selected)}</h2>
			{#if selected !== null}
				<button type="button" class="clear" onclick={() => (selected = null)}>Xem tất cả</button>
			{/if}
		</div>

		{#each visible as group (group.key)}
			{#if selected === null}
				<h3>{formatDayKey(group.key)}</h3>
			{/if}
			<ul>
				{#each group.events as event (event.id)}
					<li><EventCard {event} /></li>
				{/each}
			</ul>
		{:else}
			{#if !data.events.ok}
				<p class="unavailable" role="status">Chưa tải được sự kiện.</p>
			{:else}
				<p class="empty">Chưa có sự kiện nào. <a href="/events/new">Tạo một buổi?</a></p>
			{/if}
		{/each}
	</section>
</main>

<style>
	.top {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: calc(var(--space-3) + env(safe-area-inset-top)) var(--space-4) var(--space-2);
	}
	.hello {
		margin: 0;
		color: var(--c-ink-soft);
	}
	.hello strong {
		color: var(--c-ink);
	}
	.me {
		display: grid;
		place-items: center;
		width: var(--tap);
		height: var(--tap);
		border-radius: 50%;
		background: var(--c-court);
		color: #fff;
		font-weight: 800;
		text-decoration: none;
	}
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.create {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: var(--space-3);
	}
	.create a {
		display: flex;
		align-items: center;
		justify-content: center;
		gap: var(--space-2);
		min-height: 52px;
		border-radius: var(--radius-lg);
		background: var(--c-court);
		color: #fff;
		font-weight: 700;
		text-decoration: none;
	}
	.create a + a {
		background: var(--c-surface);
		color: var(--c-court);
		box-shadow: inset 0 0 0 2px var(--c-court);
	}
	.create a:active {
		transform: scale(0.98);
	}
	.events-head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
	}
	h2 {
		margin: var(--space-2) 0 0;
		font-size: var(--text-lg);
		font-weight: 800;
	}
	.recent-h {
		margin: 0 0 var(--space-2);
	}
	h3 {
		margin: var(--space-4) 0 var(--space-2);
		font-size: var(--text-xs);
		font-weight: 700;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--c-ink-soft);
	}
	.clear {
		min-height: var(--tap);
		border: 0;
		background: none;
		color: var(--c-court);
		font: inherit;
		font-weight: 600;
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	.unavailable {
		margin: 0;
		padding: var(--space-3) var(--space-4);
		border-radius: var(--radius-sm);
		background: var(--c-surface);
		border: 1px dashed var(--c-line);
		color: var(--c-ink-soft);
		font-size: var(--text-sm);
	}
	.empty {
		color: var(--c-ink-soft);
	}
</style>
