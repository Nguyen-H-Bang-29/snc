<script lang="ts">
	import { PUBLIC_GOOGLE_ENABLED } from '$app/env/public';
	import type { Schemas } from '#lib/api/client.js';
	import OtpForm from './OtpForm.svelte';
	import PasswordAuthForm from './PasswordAuthForm.svelte';

	type Method = 'otp' | 'password';

	interface Props {
		inviteToken?: string;
		onsignedin: (result: Schemas['LoginResult']) => Promise<void> | void;
	}

	let { inviteToken, onsignedin }: Props = $props();

	// Remember the last method on this device: returning password users skip a tap.
	const STORAGE_KEY = 'snc.signin.method';
	const stored = typeof localStorage === 'undefined' ? null : localStorage.getItem(STORAGE_KEY);
	let method = $state<Method>(stored === 'password' ? 'password' : 'otp');

	function choose(next: Method): void {
		method = next;
		localStorage.setItem(STORAGE_KEY, next);
	}

	// Gated on the static flag so the bundler drops the Google path entirely when it is off.
	const googleHref = $derived(
		!PUBLIC_GOOGLE_ENABLED
			? null
			: inviteToken === undefined
				? '/api/auth/google/start'
				: `/api/auth/google/start?invite=${encodeURIComponent(inviteToken)}`
	);
</script>

<div class="tabs" role="tablist" aria-label="Cách đăng nhập">
	<button type="button" role="tab" aria-selected={method === 'otp'} onclick={() => choose('otp')}>
		Mã qua email
	</button>
	<button
		type="button"
		role="tab"
		aria-selected={method === 'password'}
		onclick={() => choose('password')}
	>
		Mật khẩu
	</button>
</div>

<div role="tabpanel">
	{#if method === 'otp'}
		<OtpForm {inviteToken} submitLabel={inviteToken ? 'Tham gia' : 'Đăng nhập'} {onsignedin} />
	{:else}
		<PasswordAuthForm {inviteToken} {onsignedin} />
	{/if}
</div>

{#if googleHref}
	<!-- Full navigation, not fetch: the OIDC dance is a chain of redirects that ends with the cookie set. -->
	<a class="secondary google" href={googleHref} data-sveltekit-reload>Đăng nhập với Google</a>
{/if}

<style>
	.tabs {
		display: grid;
		grid-template-columns: 1fr 1fr;
		padding: var(--space-1);
		border-radius: var(--radius-lg);
		background: var(--c-line);
	}
	.tabs button {
		min-height: var(--tap);
		border: 0;
		border-radius: calc(var(--radius-lg) - 4px);
		background: transparent;
		color: var(--c-ink-soft);
		font: inherit;
		font-weight: 700;
	}
	.tabs button[aria-selected='true'] {
		background: var(--c-surface);
		color: var(--c-court);
		box-shadow: 0 1px 3px rgb(0 0 0 / 0.12);
	}
	[role='tabpanel'] {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.google {
		display: grid;
		place-items: center;
		text-decoration: none;
	}
</style>
