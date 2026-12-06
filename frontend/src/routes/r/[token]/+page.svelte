<script lang="ts">
	import { goto } from '$app/navigation';
	import { ApiError, api, unwrap } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { formatDateTime } from '#lib/format.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	/** SPEC §4 Password: NIST SP 800-63B, 8–128 chars, no composition rules. */
	const MIN = 8;
	const MAX = 128;

	let password = $state('');
	let show = $state(false);
	let busy = $state(false);
	let message = $state<string | null>(null);

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		busy = true;
		message = null;
		try {
			await unwrap(
				api.POST('/auth/password-reset', { body: { token: data.token, new_password: password } })
			);
			await goto('/', { replaceState: true, invalidateAll: true });
		} catch (e: unknown) {
			// 422 here is the policy check (too common / bad length): say so, not "invalid info".
			message =
				e instanceof ApiError && e.code === 'validation_failed'
					? 'Mật khẩu này quá phổ biến hoặc không hợp lệ. Chọn mật khẩu khác (8–128 ký tự).'
					: errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>Đặt lại mật khẩu · SNC</title>
	<meta name="referrer" content="no-referrer" />
</svelte:head>

<main>
	<h1>Đặt mật khẩu</h1>
	{#if data.info === null}
		<p class="error" role="alert">
			Link không hợp lệ, đã dùng hoặc đã hết hạn. Nhờ người quản lý bạn tạo link mới.
		</p>
		<a class="link" href="/login">Đăng nhập bằng email</a>
	{:else}
		<p>
			Đặt mật khẩu mới cho <strong>{data.info.display_name}</strong>. Link do
			{data.info.created_by} tạo, hết hạn {formatDateTime(data.info.expires_at)}.
		</p>
		<form onsubmit={submit}>
			<label for="password">Mật khẩu mới ({MIN}–{MAX} ký tự)</label>
			<input
				id="password"
				type={show ? 'text' : 'password'}
				autocomplete="new-password"
				minlength={MIN}
				maxlength={MAX}
				required
				bind:value={password}
			/>
			<label class="show">
				<input type="checkbox" bind:checked={show} /> Hiện mật khẩu
			</label>
			<button type="submit" class="primary" disabled={busy || password.length < MIN}>
				{busy ? 'Đang lưu…' : 'Lưu và đăng nhập'}
			</button>
		</form>
		<p class="note">Các phiên đăng nhập khác của tài khoản này sẽ bị đăng xuất.</p>
		{#if message}<p class="error" role="alert">{message}</p>{/if}
	{/if}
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
	}
	.show {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		min-height: var(--tap);
		font-weight: 500;
	}
	.show input {
		width: 20px;
		height: 20px;
		accent-color: var(--c-court);
	}
	.note {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
</style>
