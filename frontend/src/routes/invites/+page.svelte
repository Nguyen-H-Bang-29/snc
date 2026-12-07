<script lang="ts">
	import { invalidateAll } from '$app/navigation';
	import InviteCreator from '#lib/components/InviteCreator.svelte';
	import InviteList from '#lib/components/InviteList.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>Mời thành viên · SNC</title>
</svelte:head>

<PageHeader title="Mời thành viên" back="/me" />

<main>
	<section class="card" aria-labelledby="new-heading">
		<h2 id="new-heading">Link mời mới</h2>
		{#if data.me.can_invite}
			<InviteCreator isRoot={data.me.is_root} oncreated={invalidateAll} />
		{:else}
			<p class="muted">Bạn chưa được quyền mời. Người quản lý bạn có thể bật quyền này.</p>
		{/if}
	</section>

	<section class="card" aria-labelledby="list-heading">
		<h2 id="list-heading">Link đã tạo</h2>
		{#if data.invites.ok}
			<InviteList invites={data.invites.data} onchanged={invalidateAll} />
		{:else}
			<p class="muted" role="status">Chưa tải được danh sách lời mời.</p>
		{/if}
	</section>
</main>

<style>
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	h2 {
		margin: 0 0 var(--space-3);
		font-size: var(--text-base);
		font-weight: 800;
	}
	.muted {
		margin: 0;
		color: var(--c-ink-soft);
	}
</style>
