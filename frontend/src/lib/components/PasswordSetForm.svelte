<script lang="ts">
	import { api, ApiError, unwrap } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { passwordLengthOk } from '#lib/password.js';
	import PasswordField from './PasswordField.svelte';

	interface Props {
		/** SPEC A8: the current password is required once one is set. */
		hasPassword: boolean;
		email: string;
		ondone: () => Promise<void> | void;
	}

	let { hasPassword, email, ondone }: Props = $props();

	let current = $state('');
	let next = $state('');
	let busy = $state(false);
	let message = $state<string | null>(null);

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		busy = true;
		message = null;
		try {
			await unwrap(
				api.PUT('/me/password', {
					body: hasPassword
						? { current_password: current, new_password: next }
						: { new_password: next }
				})
			);
			current = '';
			next = '';
			await ondone();
		} catch (e: unknown) {
			message =
				e instanceof ApiError && e.code === 'credentials_invalid'
					? 'Mật khẩu hiện tại không đúng.'
					: e instanceof ApiError && e.code === 'validation_failed'
						? 'Mật khẩu mới quá phổ biến hoặc không hợp lệ (8–128 ký tự).'
						: errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit}>
	<!-- Lets password managers file the new password under the right account. -->
	<input type="email" autocomplete="username" value={email} hidden readonly />
	{#if hasPassword}
		<PasswordField
			id="current-password"
			label="Mật khẩu hiện tại"
			autocomplete="current-password"
			bind:value={current}
		/>
	{/if}
	<PasswordField
		id="new-password"
		label="Mật khẩu mới (8–128 ký tự)"
		autocomplete="new-password"
		bind:value={next}
	/>
	<button
		type="submit"
		class="primary"
		disabled={busy || !passwordLengthOk(next) || (hasPassword && current.length === 0)}
	>
		{busy ? 'Đang lưu…' : hasPassword ? 'Đổi mật khẩu' : 'Đặt mật khẩu'}
	</button>
	<p class="note">Các thiết bị khác đang đăng nhập sẽ bị đăng xuất.</p>
</form>
{#if message}<p class="error" role="alert">{message}</p>{/if}

<style>
	.note {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
</style>
