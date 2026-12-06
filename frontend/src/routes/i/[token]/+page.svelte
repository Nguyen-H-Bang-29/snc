<script lang="ts">
	import { goto } from '$app/navigation';
	import OtpForm from '#lib/components/OtpForm.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// SPEC A2: is_new should lead to a confirm-display-name step (PATCH /me); it's skipped until that
	// endpoint ships, so new members keep the server-assigned name for now.
	async function signedIn(): Promise<void> {
		await goto('/', { replaceState: true, invalidateAll: true });
	}
</script>

<svelte:head>
	<title>Lời mời · SNC</title>
	<meta name="referrer" content="no-referrer" />
</svelte:head>

<main>
	<h1>SNC</h1>
	<p class="lead">
		{#if data.invite.ok}
			<strong>{data.invite.data.inviter.display_name}</strong> mời bạn tham gia SNC.
		{:else}
			Bạn được mời tham gia SNC.
		{/if}
		Nhập email để nhận mã, đăng nhập lần đầu sẽ tạo tài khoản.
	</p>
	<OtpForm inviteToken={data.token} submitLabel="Tham gia" onsignedin={signedIn} />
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
	.lead {
		margin: 0;
	}
</style>
