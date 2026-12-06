<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { Schemas } from '#lib/api/client.js';
	import { formatVnd } from '#lib/format.js';

	interface Props {
		balances: Schemas['Balances'];
	}

	let { balances }: Props = $props();
</script>

<section class="card" aria-labelledby="debt-heading">
	{#if balances.owe.length === 0}
		<h2 id="debt-heading" class="label">Bạn không nợ ai</h2>
	{:else}
		<h2 id="debt-heading" class="label">Bạn đang nợ</h2>
		<p class="total owe">{formatVnd(balances.owe_vnd)}</p>
		<ul>
			{#each balances.owe as share (share.bill_id)}
				<li>
					<div class="who">
						<span class="name">{share.counterparty.display_name}</span>
						<span class="bill">{share.title}</span>
					</div>
					<span class="amount">{formatVnd(share.amount_vnd)}</span>
					<a class="pay" href="/bills/{share.bill_id}">Trả</a>
				</li>
			{/each}
		</ul>
	{/if}
	{#if balances.owed.length > 0}
		<a class="owed" href="/bills">
			Người khác nợ bạn <strong>{formatVnd(balances.owed_vnd)}</strong>
			<ChevronRight size={18} strokeWidth={2.25} aria-hidden="true" />
		</a>
	{/if}
</section>

<style>
	.card {
		background: var(--c-surface);
		border-radius: var(--radius-lg);
		box-shadow: var(--shadow-card);
		padding: var(--space-4);
	}
	.label {
		margin: 0;
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	.total {
		margin: var(--space-1) 0 var(--space-3);
		font-size: var(--text-hero);
		font-weight: 800;
		letter-spacing: -0.02em;
		line-height: 1.1;
	}
	.owe {
		color: var(--c-owe);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: grid;
		grid-template-columns: 1fr auto auto;
		align-items: center;
		gap: var(--space-3);
		padding: var(--space-2) 0;
		border-top: 1px solid var(--c-line);
	}
	.who {
		display: flex;
		flex-direction: column;
		min-width: 0;
	}
	.name {
		font-weight: 600;
	}
	.bill {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.amount {
		font-weight: 600;
	}
	.pay {
		display: inline-grid;
		place-items: center;
		min-width: var(--tap);
		min-height: var(--tap);
		padding: 0 var(--space-4);
		border-radius: 999px;
		background: var(--c-owe);
		color: #fff;
		font-weight: 700;
		text-decoration: none;
	}
	.pay:active {
		transform: scale(0.96);
	}
	.owed {
		display: flex;
		gap: var(--space-2);
		align-items: center;
		min-height: var(--tap);
		margin-top: var(--space-2);
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
		text-decoration: none;
	}
	.owed strong {
		color: var(--c-court);
	}
	.owed :global(svg) {
		flex: none;
		margin-left: auto;
	}
</style>
