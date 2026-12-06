<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { goto, invalidateAll } from '$app/navigation';
	import { ApiError, api, unwrap } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import DisplayNameForm from '#lib/components/DisplayNameForm.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import PasswordSetForm from '#lib/components/PasswordSetForm.svelte';
	import { formatDateTime } from '#lib/format.js';
	import { setMe } from '#lib/session.svelte.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const me = $derived(data.me);
	/** While impersonating, password changes and logout are refused (SPEC §4); Thoát is in the banner. */
	const impersonating = $derived(me.impersonated_by !== null);

	let editing = $state<'name' | 'password' | null>(null);
	let notice = $state<string | null>(null);
	let signOutError = $state<string | null>(null);

	function toggle(panel: 'name' | 'password'): void {
		editing = editing === panel ? null : panel;
		notice = null;
	}

	async function saved(text: string): Promise<void> {
		editing = null;
		notice = text;
		await invalidateAll();
	}

	async function signOut(): Promise<void> {
		signOutError = null;
		try {
			await unwrap(api.POST('/auth/logout'));
		} catch (e: unknown) {
			// Already signed out (401) is success; anything else means the session may still be live.
			if (!(e instanceof ApiError && e.status === 401)) {
				signOutError = errorMessage(e);
				return;
			}
		}
		setMe(null);
		await goto('/login', { replaceState: true, invalidateAll: true });
	}
</script>

<svelte:head>
	<title>Tài khoản · SNC</title>
</svelte:head>

<PageHeader title="Tài khoản" />

<main>
	<section class="card profile">
		<div class="row">
			<div>
				<p class="name">{me.display_name}</p>
				<p class="email">
					{me.email}
					{#if !me.email_verified}<span class="tag">chưa xác minh</span>{/if}
				</p>
				{#if me.is_root}<p class="tag root">Người đứng đầu</p>{/if}
			</div>
			<EditButton label="Đổi tên" expanded={editing === 'name'} onclick={() => toggle('name')} />
		</div>
		{#if editing === 'name'}
			<DisplayNameForm
				current={me.display_name}
				submitLabel="Lưu"
				onsaved={() => saved('Đã đổi tên.')}
			/>
		{/if}
		{#if notice}<p class="notice" role="status">{notice}</p>{/if}
	</section>

	<nav class="card links" aria-label="Tiền">
		<a href="/me/payment">
			<div class="label">
				Nhận tiền
				<small>
					{me.bank !== null
						? 'Tài khoản ngân hàng'
						: me.pay_qr_url !== null
							? 'Ảnh mã QR'
							: 'Chưa có cách nhận tiền'}
				</small>
			</div>
			<ChevronRight size={18} strokeWidth={2.25} aria-hidden="true" />
		</a>
		<a href="/bills">
			Hoá đơn của tôi <ChevronRight size={18} strokeWidth={2.25} aria-hidden="true" />
		</a>
	</nav>

	<nav class="card links" aria-label="Thành viên">
		<a href="/invites">
			Mời thành viên <ChevronRight size={18} strokeWidth={2.25} aria-hidden="true" />
		</a>
		<a href="/tree">
			Cây thành viên <ChevronRight size={18} strokeWidth={2.25} aria-hidden="true" />
		</a>
	</nav>

	{#if !impersonating}
		<section class="card">
			<div class="row">
				<h2>Mật khẩu</h2>
				<EditButton
					label={me.has_password ? 'Đổi mật khẩu' : 'Đặt mật khẩu'}
					expanded={editing === 'password'}
					onclick={() => toggle('password')}
				/>
			</div>
			{#if editing === 'password'}
				<PasswordSetForm
					hasPassword={me.has_password}
					email={me.email}
					ondone={() => saved('Đã lưu mật khẩu.')}
				/>
			{:else}
				<p class="muted">
					{me.has_password
						? 'Đã đặt. Bạn có thể đăng nhập bằng email và mật khẩu.'
						: 'Chưa đặt. Hiện bạn đăng nhập bằng mã qua email.'}
				</p>
			{/if}
		</section>
	{/if}

	<section class="card" aria-labelledby="imp-heading">
		<h2 id="imp-heading">Ai đã xem với tư cách bạn</h2>
		{#if !data.impersonations.ok}
			<p class="muted">Chưa tải được.</p>
		{:else if data.impersonations.data.length === 0}
			<p class="muted">Chưa ai trong 30 ngày qua.</p>
		{:else}
			<ul class="imps">
				{#each data.impersonations.data as imp (imp.started_at)}
					<li>
						<strong>{imp.actor.display_name}</strong>
						<span class="muted">
							{formatDateTime(imp.started_at)} – {imp.ended_at === null
								? `hết hạn ${formatDateTime(imp.expires_at)}`
								: formatDateTime(imp.ended_at)}
						</span>
					</li>
				{/each}
			</ul>
		{/if}
	</section>

	{#if !impersonating}
		<button type="button" class="secondary signout" onclick={signOut}>Đăng xuất</button>
		{#if signOutError}<p class="error" role="alert">{signOutError}</p>{/if}
	{/if}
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
	.row {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: var(--space-3);
	}
	h2 {
		margin: 0;
		font-size: var(--text-base);
		font-weight: 800;
		line-height: var(--tap);
	}
	.profile p {
		margin: 0;
	}
	.profile :global(form) {
		margin-top: var(--space-3);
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
		font-size: var(--text-sm);
	}
	.notice {
		margin-top: var(--space-2) !important;
		color: var(--c-court);
		font-weight: 600;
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
	.links a + a {
		border-top: 1px solid var(--c-line);
	}
	.label {
		display: flex;
		flex-direction: column;
		padding: var(--space-2) 0;
	}
	.label small {
		font-weight: 400;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.links :global(svg) {
		flex: none;
		color: var(--c-muted);
	}
	.imps {
		list-style: none;
		margin: var(--space-2) 0 0;
		padding: 0;
	}
	.imps li {
		display: flex;
		flex-direction: column;
		padding: var(--space-2) 0;
		border-top: 1px solid var(--c-line);
	}
	.imps li:first-child {
		border-top: 0;
	}
	.signout {
		margin-top: var(--space-4);
	}
</style>
