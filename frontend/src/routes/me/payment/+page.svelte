<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { invalidateAll } from '$app/navigation';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { safeNext } from '#lib/auth.js';
	import { loadBanks } from '#lib/banks.js';
	import BankAccountForm from '#lib/components/BankAccountForm.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import PayQrForm from '#lib/components/PayQrForm.svelte';
	import { setMe } from '#lib/session.svelte.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	let me = $derived(data.me);
	/** SPEC §4: no payment-detail changes while impersonating (a manager can't redirect payments). */
	const impersonating = $derived(me.impersonated_by !== null);
	const back = $derived(safeNext(page.url.searchParams.get('next')));
	const hasMethod = $derived(me.bank !== null || me.pay_qr_url !== null);

	let banks = $state<Schemas['Bank'][] | null>(null);
	let banksError = $state<string | null>(null);
	let editing = $state<'bank' | 'qr' | null>(null);
	let busy = $state(false);
	let message = $state<string | null>(null);
	let notice = $state<string | null>(null);

	const bankInfo = $derived(
		me.bank === null ? null : (banks?.find((b) => b.bin === me.bank?.bin) ?? null)
	);

	onMount(() => {
		loadBanks().then(
			(b) => (banks = b),
			(e: unknown) => (banksError = errorMessage(e))
		);
	});

	async function saved(next: Schemas['Me'], text: string): Promise<void> {
		me = next;
		setMe(next);
		editing = null;
		notice = text;
		await invalidateAll();
	}

	async function remove(what: 'bank' | 'qr'): Promise<void> {
		busy = true;
		message = null;
		notice = null;
		try {
			if (what === 'bank') {
				await saved(await unwrap(api.PATCH('/me', { body: { bank: null } })), 'Đã xoá tài khoản.');
			} else {
				await unwrap(api.DELETE('/me/pay-qr'));
				await saved({ ...me, pay_qr_url: null }, 'Đã xoá ảnh QR.');
			}
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>Nhận tiền · SNC</title>
</svelte:head>

<PageHeader title="Nhận tiền" />

<main>
	<p class="intro">
		Người nợ bạn sẽ quét mã để chuyển khoản. Có tài khoản ngân hàng thì mã VietQR điền sẵn số tiền
		và nội dung; nếu có cả hai, VietQR được dùng.
	</p>
	{#if impersonating}
		<p class="error" role="note">Không đổi cách nhận tiền khi đang xem với tư cách người khác.</p>
	{/if}

	<section class="card" aria-labelledby="bank-h">
		<div class="row">
			<h2 id="bank-h">Tài khoản ngân hàng</h2>
			{#if me.bank !== null && !impersonating}
				<EditButton
					label="Sửa tài khoản"
					expanded={editing === 'bank'}
					onclick={() => (editing = editing === 'bank' ? null : 'bank')}
				/>
			{/if}
		</div>
		{#if me.bank !== null && editing !== 'bank'}
			<dl>
				<dt>Ngân hàng</dt>
				<dd>{bankInfo?.short_name ?? me.bank.bin}</dd>
				<dt>Số tài khoản</dt>
				<dd class="mono">{me.bank.account_no}</dd>
				<dt>Chủ tài khoản</dt>
				<dd>{me.bank.account_name}</dd>
			</dl>
			{#if !impersonating}
				<button
					type="button"
					class="link danger-link"
					disabled={busy}
					onclick={() => remove('bank')}
				>
					Xoá tài khoản
				</button>
			{/if}
		{:else if !impersonating && (me.bank === null || editing === 'bank')}
			{#if banks !== null}
				<BankAccountForm
					{banks}
					current={me.bank}
					onsaved={(m: Schemas['Me']) => saved(m, 'Đã lưu tài khoản.')}
				/>
			{:else if banksError !== null}
				<p class="error" role="alert">Chưa tải được danh sách ngân hàng. {banksError}</p>
			{:else}
				<p class="muted">Đang tải danh sách ngân hàng…</p>
			{/if}
		{:else}
			<p class="muted">Chưa có.</p>
		{/if}
	</section>

	<section class="card" aria-labelledby="qr-h">
		<div class="row">
			<h2 id="qr-h">Ảnh mã QR</h2>
			{#if me.pay_qr_url !== null && !impersonating}
				<EditButton
					label="Thay ảnh QR"
					expanded={editing === 'qr'}
					onclick={() => (editing = editing === 'qr' ? null : 'qr')}
				/>
			{/if}
		</div>
		<p class="muted">
			Ảnh QR từ app ngân hàng hoặc ví (MoMo, ZaloPay…). Người trả tự nhập số tiền.
		</p>
		{#if me.pay_qr_url !== null && editing !== 'qr'}
			<!-- Capability URL, new on every upload (SPEC v0.16): no session, no cache-busting. -->
			<img class="qr" src={me.pay_qr_url} alt="Mã QR nhận tiền của bạn" />
			{#if !impersonating}
				<button type="button" class="link danger-link" disabled={busy} onclick={() => remove('qr')}>
					Xoá ảnh
				</button>
			{/if}
		{:else if !impersonating}
			<PayQrForm onsaved={(m: Schemas['Me']) => saved(m, 'Đã lưu. Đây là mã người trả sẽ quét.')} />
		{/if}
	</section>

	{#if notice}<p class="notice" role="status">{notice}</p>{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
	{#if back !== '/' && hasMethod}
		<a class="primary back" href={back}>Tiếp tục</a>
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
	.intro,
	.muted {
		margin: 0;
		color: var(--c-ink-soft);
		font-size: var(--text-sm);
	}
	.card {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
	}
	h2 {
		margin: 0;
		font-size: var(--text-base);
		font-weight: 800;
	}
	dl {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: var(--space-1) var(--space-3);
		margin: 0;
	}
	dt {
		color: var(--c-ink-soft);
		font-size: var(--text-sm);
	}
	dd {
		margin: 0;
		font-weight: 600;
	}
	.mono {
		font-variant-numeric: tabular-nums;
		letter-spacing: 0.04em;
	}
	.qr {
		image-rendering: pixelated;
		align-self: center;
		max-width: 220px;
		border-radius: var(--radius-sm);
	}
	.danger-link {
		align-self: flex-start;
		color: var(--c-danger);
	}
	.notice {
		margin: 0;
		color: var(--c-court);
		font-weight: 600;
	}
	.back {
		display: grid;
		place-items: center;
		text-decoration: none;
	}
</style>
