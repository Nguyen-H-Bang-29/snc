<script lang="ts">
	import type { Schemas } from '#lib/api/client.js';
	import { searchBanks } from '#lib/banks.js';
	import EditButton from './EditButton.svelte';

	type Bank = Schemas['Bank'];

	interface Props {
		banks: readonly Bank[];
		/** Selected BIN. */
		value: string | null;
	}

	let { banks, value = $bindable() }: Props = $props();
	let query = $state('');
	const selected = $derived(banks.find((b) => b.bin === value) ?? null);
	const results = $derived(searchBanks(banks, query));
</script>

{#if selected !== null}
	<div class="chosen">
		<span><strong>{selected.short_name}</strong> · {selected.code}</span>
		<EditButton label="Đổi ngân hàng" onclick={() => (value = null)} />
	</div>
{:else}
	<label for="bank-search">Ngân hàng</label>
	<input
		id="bank-search"
		type="search"
		autocomplete="off"
		placeholder="Tìm: VCB, Techcombank, MB…"
		bind:value={query}
	/>
	<ul class="results" aria-label="Kết quả tìm ngân hàng">
		{#each results as b (b.bin)}
			<li>
				<button type="button" onclick={() => (value = b.bin)}>
					<strong>{b.short_name}</strong>
					<span>{b.code} · {b.name}</span>
				</button>
			</li>
		{:else}
			<li class="none">Không tìm thấy ngân hàng.</li>
		{/each}
	</ul>
{/if}

<style>
	.chosen {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-2);
		min-height: 52px;
		padding: var(--space-1) var(--space-1) var(--space-1) var(--space-3);
		border: 2px solid var(--c-court);
		border-radius: var(--radius-sm);
		background: var(--c-court-soft);
	}
	.results {
		list-style: none;
		margin: 0;
		padding: 0;
		border: 1px solid var(--c-line);
		border-radius: var(--radius-sm);
		max-height: 18rem;
		overflow-y: auto;
	}
	.results li + li {
		border-top: 1px solid var(--c-line);
	}
	.results button {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		width: 100%;
		min-height: var(--tap);
		padding: var(--space-2) var(--space-3);
		border: 0;
		background: var(--c-surface);
		color: var(--c-ink);
		font: inherit;
		text-align: left;
		cursor: pointer;
	}
	.results span {
		font-size: var(--text-xs);
		color: var(--c-ink-soft);
	}
	.none {
		padding: var(--space-3);
		color: var(--c-ink-soft);
	}
</style>
