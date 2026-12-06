<script lang="ts">
	import type { Schemas } from '#lib/api/client.js';

	interface Props {
		roster: readonly Schemas['Rsvp'][];
		meId: string;
		hostId: string;
	}

	let { roster, meId, hostId }: Props = $props();

	const going = $derived(roster.filter((r) => r.status === 'going'));
	const waiting = $derived(roster.filter((r) => r.status === 'waitlist'));
</script>

{#snippet person(r: Schemas['Rsvp'], n: number)}
	<li class:me={r.user.id === meId}>
		<span class="n">{n}</span>
		<span class="who">
			{r.user.display_name}
			{#if r.user.id === hostId}<span class="tag">chủ</span>{/if}
			{#if !r.user.active}<span class="tag off">đã rời nhóm</span>{/if}
		</span>
		{#if r.guests > 0}<span class="guests">+{r.guests}</span>{/if}
	</li>
{/snippet}

{#if going.length === 0}
	<p class="muted">Chưa ai tham gia.</p>
{:else}
	<ol>
		{#each going as r, i (r.user.id)}{@render person(r, i + 1)}{/each}
	</ol>
{/if}
{#if waiting.length > 0}
	<h3>Danh sách chờ (theo thứ tự)</h3>
	<ol class="wait">
		{#each waiting as r, i (r.user.id)}{@render person(r, i + 1)}{/each}
	</ol>
{/if}

<style>
	ol {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		min-height: 44px;
		border-top: 1px solid var(--c-line);
	}
	li:first-child {
		border-top: 0;
	}
	li.me .who {
		font-weight: 800;
	}
	.n {
		width: 1.5rem;
		text-align: right;
		color: var(--c-muted);
		font-size: var(--text-sm);
	}
	.who {
		flex: 1;
		font-weight: 600;
	}
	.guests {
		padding: 0 var(--space-2);
		border-radius: 999px;
		background: var(--c-court-soft);
		color: var(--c-court);
		font-size: var(--text-sm);
		font-weight: 700;
	}
	.wait .guests {
		background: var(--c-owe-soft);
		color: var(--c-owe);
	}
	.tag {
		margin-left: var(--space-1);
		padding: 0 var(--space-2);
		border-radius: 999px;
		background: var(--c-line);
		color: var(--c-ink-soft);
		font-size: var(--text-xs);
		font-weight: 600;
	}
	h3 {
		margin: var(--space-4) 0 var(--space-1);
		font-size: var(--text-xs);
		font-weight: 700;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--c-owe);
	}
	.muted {
		margin: 0;
		color: var(--c-ink-soft);
	}
</style>
