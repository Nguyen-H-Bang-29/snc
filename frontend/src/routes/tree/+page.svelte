<script lang="ts">
	import { invalidateAll } from '$app/navigation';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import TreeRow from '#lib/components/TreeRow.svelte';
	import { descendantCount, isPeerPlaced } from '#lib/tree.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const activeCount = $derived(data.nodes.filter((n) => n.active).length);
	const manages = $derived(data.nodes.some((n) => n.can_manage));
</script>

<svelte:head>
	<title>Cây thành viên · SNC</title>
</svelte:head>

<PageHeader title="Cây thành viên" back="/me" />

<main>
	<p class="summary">
		{activeCount} thành viên đang hoạt động{manages
			? ' · chạm vào người bạn quản lý để thao tác'
			: ''}
	</p>
	<ul>
		{#each data.nodes as node (node.id)}
			<TreeRow
				{node}
				isMe={node.id === data.meId}
				peer={isPeerPlaced(node)}
				branchSize={descendantCount(data.nodes, node.id)}
				onchanged={invalidateAll}
			/>
		{/each}
	</ul>
</main>

<style>
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.summary {
		margin: 0 0 var(--space-3);
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
</style>
