<script lang="ts">
	import { goto } from '$app/navigation';
	import DisplayNameForm from '#lib/components/DisplayNameForm.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const home = (): Promise<void> => goto('/', { replaceState: true, invalidateAll: true });
</script>

<svelte:head>
	<title>Chào mừng · SNC</title>
</svelte:head>

<main>
	<h1>Chào mừng!</h1>
	<p>Mọi người sẽ thấy bạn với tên này. Bạn có thể đổi sau trong Tài khoản.</p>
	<DisplayNameForm current={data.me.display_name} submitLabel="Tiếp tục" onsaved={home} />
	<button type="button" class="link" onclick={home}>Bỏ qua</button>
</main>

<style>
	main {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 400px;
		margin: 0 auto;
		padding: calc(var(--space-8) * 2 + env(safe-area-inset-top)) var(--space-4) var(--space-8);
	}
	h1 {
		margin: 0;
		font-size: var(--text-hero);
		font-weight: 800;
		color: var(--c-court);
	}
	p {
		margin: 0;
		color: var(--c-ink-soft);
	}
</style>
