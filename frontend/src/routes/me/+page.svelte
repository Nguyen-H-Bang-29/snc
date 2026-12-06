<script lang="ts">
	import InviteCreator from '#lib/components/InviteCreator.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const me = $derived(data.me);
</script>

<svelte:head>
	<title>Tài khoản · SNC</title>
</svelte:head>

<PageHeader title="Tài khoản" />

<main>
	<section class="card profile">
		<p class="name">{me.display_name}</p>
		<p class="email">
			{me.email}
			{#if !me.email_verified}<span class="tag">chưa xác minh</span>{/if}
		</p>
		{#if me.is_root}<p class="tag root">Người đứng đầu</p>{/if}
	</section>

	<section class="card" aria-labelledby="invite-heading">
		<h2 id="invite-heading">Mời thành viên</h2>
		{#if me.can_invite}
			<InviteCreator isRoot={me.is_root} />
		{:else}
			<p class="muted">Bạn chưa được quyền mời. Người quản lý bạn có thể bật quyền này.</p>
		{/if}
	</section>

	<nav class="card links" aria-label="Khác">
		<a href="/tree">Cây thành viên <span aria-hidden="true">›</span></a>
	</nav>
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
	.profile p {
		margin: 0;
	}
	.name {
		font-size: var(--text-lg);
		font-weight: 800;
	}
	.email {
		color: var(--c-ink-soft);
		overflow-wrap: anywhere;
	}
	.tag {
		display: inline-block;
		margin-left: var(--space-1);
		padding: 0 var(--space-2);
		border-radius: 999px;
		background: var(--c-owe-soft);
		color: var(--c-owe);
		font-size: var(--text-xs);
		font-weight: 700;
	}
	.root {
		margin: var(--space-2) 0 0 !important;
		background: var(--c-court-soft);
		color: var(--c-court);
	}
	.muted {
		margin: 0;
		color: var(--c-ink-soft);
	}
	.links {
		padding: 0 var(--space-4);
	}
	.links a {
		display: flex;
		justify-content: space-between;
		align-items: center;
		min-height: 52px;
		font-weight: 600;
		text-decoration: none;
	}
	.links span {
		font-size: var(--text-lg);
		color: var(--c-muted);
	}
</style>
