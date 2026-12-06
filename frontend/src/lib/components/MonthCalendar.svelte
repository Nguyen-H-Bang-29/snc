<script lang="ts">
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { WEEKDAY_LABELS, monthGrid, type YearMonth } from '#lib/calendar.js';

	interface Props {
		month: YearMonth;
		today: string;
		/** Day keys that have at least one upcoming event. */
		marked: ReadonlySet<string>;
		selected: string | null;
		canPrev: boolean;
		onselect: (key: string | null) => void;
		onmonth: (delta: -1 | 1) => void;
	}

	let { month, today, marked, selected, canPrev, onselect, onmonth }: Props = $props();

	const weeks = $derived(monthGrid(month));
</script>

<section class="cal" aria-label="Lịch tháng {month.month}/{month.year}">
	<header>
		<button
			type="button"
			class="nav"
			onclick={() => onmonth(-1)}
			disabled={!canPrev}
			aria-label="Tháng trước"
		>
			<ChevronLeft size={20} strokeWidth={2.25} aria-hidden="true" />
		</button>
		<h2>Tháng {month.month}<span>/{month.year}</span></h2>
		<button type="button" class="nav" onclick={() => onmonth(1)} aria-label="Tháng sau">
			<ChevronRight size={20} strokeWidth={2.25} aria-hidden="true" />
		</button>
	</header>
	<div class="grid" role="grid">
		<div class="row" role="row">
			{#each WEEKDAY_LABELS as label (label)}
				<span class="wd" role="columnheader">{label}</span>
			{/each}
		</div>
		{#each weeks as week (week[0].key)}
			<div class="row" role="row">
				{#each week as cell (cell.key)}
					{@const has = marked.has(cell.key)}
					<button
						type="button"
						role="gridcell"
						class="day"
						class:out={!cell.inMonth}
						class:past={cell.key < today}
						class:today={cell.key === today}
						class:has
						aria-selected={selected === cell.key}
						aria-label="{cell.day}/{cell.key.slice(5, 7)}{has ? ', có sự kiện' : ''}"
						disabled={!has}
						onclick={() => onselect(selected === cell.key ? null : cell.key)}
					>
						{cell.day}
					</button>
				{/each}
			</div>
		{/each}
	</div>
</section>

<style>
	.cal {
		background: var(--c-surface);
		border-radius: var(--radius-lg);
		box-shadow: var(--shadow-card);
		padding: var(--space-3);
	}
	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
	}
	h2 {
		margin: 0;
		font-size: var(--text-lg);
		font-weight: 800;
	}
	h2 span {
		color: var(--c-muted);
		font-weight: 600;
	}
	.nav {
		display: grid;
		place-items: center;
		padding: 0;
		width: var(--tap);
		height: var(--tap);
		border: 0;
		border-radius: 50%;
		background: transparent;
		color: var(--c-court);
	}
	.nav:disabled {
		color: var(--c-line);
	}
	.row {
		display: grid;
		grid-template-columns: repeat(7, 1fr);
	}
	.wd {
		text-align: center;
		font-size: var(--text-xs);
		font-weight: 700;
		color: var(--c-muted);
		padding: var(--space-1) 0;
	}
	.day {
		position: relative;
		aspect-ratio: 1;
		min-height: 40px;
		border: 0;
		border-radius: 50%;
		background: transparent;
		font: inherit;
		font-size: var(--text-sm);
		color: var(--c-ink);
		transition: background var(--duration-fast);
	}
	.day:disabled {
		color: var(--c-ink-soft);
	}
	.day.out,
	.day.past {
		color: var(--c-muted);
	}
	.day.today {
		box-shadow: inset 0 0 0 2px var(--c-court);
		font-weight: 800;
	}
	.day.has {
		font-weight: 700;
		color: var(--c-court);
	}
	.day.has::after {
		content: '';
		position: absolute;
		left: 50%;
		bottom: 18%;
		width: 5px;
		height: 5px;
		margin-left: -2.5px;
		border-radius: 50%;
		background: currentColor;
	}
	.day[aria-selected='true'] {
		background: var(--c-court);
		color: #fff;
	}
</style>
