<script lang="ts">
	import { goto } from '$app/navigation';
	import type { Schemas } from '#lib/api/client.js';
	import SignInMethods from '#lib/components/SignInMethods.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// SPEC A2: a new account confirms its display name next; an existing one goes home.
	async function signedIn(result: Schemas['LoginResult']): Promise<void> {
		await goto(result.is_new ? '/welcome' : '/', { replaceState: true, invalidateAll: true });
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
		Tạo tài khoản bằng mật khẩu hoặc mã gửi qua email.
	</p>
	<SignInMethods inviteToken={data.token} onsignedin={signedIn} />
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
