<script lang="ts">
	import { api, ApiError, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { passwordLengthOk } from '#lib/password.js';
	import PasswordField from './PasswordField.svelte';

	interface Props {
		/** With a token: create the account (POST /auth/password/signup). Without: sign in. */
		inviteToken?: string;
		onsignedin: (result: Schemas['LoginResult']) => Promise<void> | void;
	}

	let { inviteToken, onsignedin }: Props = $props();

	let email = $state('');
	let password = $state('');
	let busy = $state(false);
	let message = $state<string | null>(null);

	const signup = $derived(inviteToken !== undefined);
	const ready = $derived(signup ? passwordLengthOk(password) : password.length > 0);

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		busy = true;
		message = null;
		try {
			const result =
				inviteToken === undefined
					? await unwrap(
							api.POST('/auth/password/login', { body: { email: email.trim(), password } })
						)
					: await unwrap(
							api.POST('/auth/password/signup', {
								body: { email: email.trim(), password, invite_token: inviteToken }
							})
						);
			await onsignedin(result);
		} catch (e: unknown) {
			message =
				signup && e instanceof ApiError && e.code === 'validation_failed'
					? 'Mật khẩu quá phổ biến hoặc email không hợp lệ. Thử mật khẩu khác.'
					: errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit}>
	<label for="pw-email">Email</label>
	<input
		id="pw-email"
		type="email"
		autocomplete={signup ? 'email' : 'username'}
		inputmode="email"
		required
		maxlength="254"
		bind:value={email}
	/>
	<PasswordField
		id="pw-password"
		label={signup ? 'Tạo mật khẩu (8–128 ký tự)' : 'Mật khẩu'}
		autocomplete={signup ? 'new-password' : 'current-password'}
		bind:value={password}
	/>
	<button type="submit" class="primary" disabled={busy || !ready}>
		{#if busy}Đang xử lý…{:else}{signup ? 'Tạo tài khoản' : 'Đăng nhập'}{/if}
	</button>
</form>

{#if message}<p class="error" role="alert">{message}</p>{/if}
