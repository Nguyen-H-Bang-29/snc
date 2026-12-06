<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { safeNext } from '#lib/auth.js';
	import OtpForm from '#lib/components/OtpForm.svelte';

	// Email OTP (SPEC A3). Password and Google sign-in join here once the backend ships them.
	async function signedIn(): Promise<void> {
		await goto(safeNext(page.url.searchParams.get('next')), {
			replaceState: true,
			invalidateAll: true
		});
	}
</script>

<svelte:head>
	<title>Đăng nhập · SNC</title>
</svelte:head>

<main>
	<h1>SNC</h1>
	<OtpForm onsignedin={signedIn} />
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
		margin: 0 0 var(--space-4);
		font-size: var(--text-hero);
		font-weight: 800;
		color: var(--c-court);
		letter-spacing: -0.02em;
	}
</style>
