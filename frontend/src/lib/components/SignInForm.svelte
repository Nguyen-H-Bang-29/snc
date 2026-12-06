<script lang="ts">
	import { PUBLIC_GOOGLE_ENABLED } from '$app/env/public';
	import { ApiError, api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { secretKind } from '#lib/signin.js';
	import PasswordField from './PasswordField.svelte';

	interface Props {
		/** Present on the invite page (SPEC A2): a code or a new password creates the account. */
		inviteToken?: string;
		onsignedin: (result: Schemas['LoginResult']) => Promise<void> | void;
	}

	let { inviteToken, onsignedin }: Props = $props();

	/**
	 * SPEC v0.10: mail goes out after the 204, so the client can't know it arrived; resend is the
	 * recovery. The cooldown keeps people from burning the 5-sends/hour budget by tapping repeatedly.
	 */
	const RESEND_COOLDOWN_S = 30;

	let email = $state('');
	let secret = $state('');
	/** The address the last code went to; editing the email starts over. */
	let sentTo = $state<string | null>(null);
	let cooldown = $state(0);
	let busy = $state<'send' | 'signin' | null>(null);
	let message = $state<string | null>(null);
	let notice = $state<string | null>(null);

	const signup = $derived(inviteToken !== undefined);
	const trimmed = $derived(email.trim());
	const sent = $derived(sentTo !== null && sentTo === trimmed);
	const kind = $derived(secretKind(secret));
	const canSignIn = $derived(trimmed !== '' && kind !== 'incomplete' && busy === null);
	const submitLabel = $derived(
		!signup ? 'Đăng nhập' : kind === 'password' ? 'Tạo tài khoản' : 'Tham gia'
	);

	// Gated on the static flag so the bundler drops the Google path entirely when it is off.
	const googleHref = $derived(
		!PUBLIC_GOOGLE_ENABLED
			? null
			: inviteToken === undefined
				? '/api/auth/google/start'
				: `/api/auth/google/start?invite=${encodeURIComponent(inviteToken)}`
	);

	$effect(() => {
		if (cooldown <= 0) return;
		const timer = setTimeout(() => (cooldown -= 1), 1000);
		return () => clearTimeout(timer);
	});

	async function sendCode(): Promise<void> {
		if (trimmed === '' || busy !== null || (sent && cooldown > 0)) return;
		const again = sent;
		busy = 'send';
		message = null;
		notice = null;
		try {
			await unwrap(
				api.POST('/auth/otp/request', { body: { email: trimmed, invite_token: inviteToken } })
			);
			sentTo = trimmed;
			cooldown = RESEND_COOLDOWN_S;
			if (again) notice = 'Đã gửi lại. Mã mới thay cho mã cũ.';
			document.getElementById('signin-secret')?.focus();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = null;
		}
	}

	function signIn(): Promise<Schemas['LoginResult']> {
		if (kind === 'code') {
			const body = { email: trimmed, code: secret, invite_token: inviteToken };
			return unwrap(api.POST('/auth/otp/verify', { body }));
		}
		return inviteToken === undefined
			? unwrap(api.POST('/auth/password/login', { body: { email: trimmed, password: secret } }))
			: unwrap(
					api.POST('/auth/password/signup', {
						body: { email: trimmed, password: secret, invite_token: inviteToken }
					})
				);
	}

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (!canSignIn) return;
		busy = 'signin';
		message = null;
		try {
			await onsignedin(await signIn());
		} catch (e: unknown) {
			message =
				signup && kind === 'password' && e instanceof ApiError && e.code === 'validation_failed'
					? 'Mật khẩu quá phổ biến hoặc email không hợp lệ. Thử mật khẩu khác.'
					: errorMessage(e);
		} finally {
			busy = null;
		}
	}

	// Enter in the email field with nothing below yet means "send me a code".
	function emailKey(event: KeyboardEvent): void {
		if (event.key !== 'Enter' || secret !== '') return;
		event.preventDefault();
		void sendCode();
	}
</script>

<form onsubmit={submit}>
	<label for="signin-email">Email</label>
	<input
		id="signin-email"
		type="email"
		autocomplete={signup ? 'email' : 'username'}
		inputmode="email"
		required
		maxlength="254"
		bind:value={email}
		onkeydown={emailKey}
	/>

	<button
		type="button"
		class="secondary"
		disabled={trimmed === '' || busy !== null || (sent && cooldown > 0)}
		onclick={sendCode}
	>
		{#if busy === 'send'}Đang gửi…{:else if !sent}Gửi mã qua email{:else if cooldown > 0}Gửi lại mã
			({cooldown}s){:else}Gửi lại mã{/if}
	</button>
	{#if sent}
		<p class="hint">
			Mã 6 số chỉ được gửi tới <strong>{sentTo}</strong>
			{signup ? 'nếu lời mời còn hiệu lực.' : 'nếu email này đã có tài khoản.'}
			Hiệu lực 10 phút. Không thấy sau 1–2 phút? Xem thư rác hoặc gửi lại.
		</p>
	{/if}

	{#if notice && sent}<p class="notice" role="status">{notice}</p>{/if}

	<p class="or"><span>{signup ? 'hoặc tạo mật khẩu' : 'hoặc mật khẩu'}</span></p>

	<PasswordField
		id="signin-secret"
		label={signup ? 'Mật khẩu mới (từ 8 ký tự) hoặc mã 6 số' : 'Mật khẩu hoặc mã 6 số'}
		autocomplete={sent ? 'one-time-code' : signup ? 'new-password' : 'current-password'}
		enforceMinLength={false}
		bind:value={secret}
	/>

	<button type="submit" class="primary" disabled={!canSignIn}>
		{busy === 'signin' ? 'Đang xử lý…' : submitLabel}
	</button>
</form>

{#if message}<p class="error" role="alert">{message}</p>{/if}

{#if googleHref}
	<!-- Full navigation, not fetch: the OIDC dance is a chain of redirects that ends with the cookie set. -->
	<a class="secondary google" href={googleHref} data-sveltekit-reload>Đăng nhập với Google</a>
{/if}

<style>
	.hint {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.notice {
		margin: 0;
		color: var(--c-court);
		font-weight: 600;
	}
	.or {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		margin: var(--space-2) 0 0;
		color: var(--c-muted);
		font-size: var(--text-sm);
		font-weight: 600;
	}
	.or::before,
	.or::after {
		content: '';
		flex: 1;
		border-top: 1px solid var(--c-line);
	}
	.google {
		display: grid;
		place-items: center;
		text-decoration: none;
	}
</style>
