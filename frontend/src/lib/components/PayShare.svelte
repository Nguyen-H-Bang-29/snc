<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { formatVnd } from '#lib/format.js';
	import CopyField from './CopyField.svelte';
	import QrCode from './QrCode.svelte';

	interface Props {
		bill: Schemas['Bill'];
		share: Schemas['Share'];
		busy: boolean;
		onstatus: (status: Schemas['ShareStatus']) => void;
	}

	let { bill, share, busy, onstatus }: Props = $props();
	const unpaid = $derived(share.status === 'unpaid' && bill.state !== 'voided');

	let payment = $state<Schemas['SharePayment'] | null>(null);
	let failed = $state(false);

	// C2: how to pay, only while there is something to pay. Reset first so another bill's QR never
	// shows under this bill's creditor, and drop replies for a bill/share we've moved away from.
	$effect(() => {
		payment = null;
		failed = false;
		if (!unpaid) return;
		const params = { path: { id: bill.id, debtor_id: share.debtor.id } };
		let current = true;
		unwrap(api.GET('/bills/{id}/shares/{debtor_id}/payment', { params })).then(
			(p) => {
				if (current) payment = p;
			},
			() => {
				if (current) failed = true;
			}
		);
		return () => {
			current = false;
		};
	});
</script>

<section class="card pay" aria-labelledby="pay-h">
	<h2 id="pay-h">
		{unpaid ? 'Bạn cần trả' : share.status === 'paid' ? 'Bạn đã trả' : 'Phần của bạn'}
	</h2>
	<p class="amount" class:paid={share.status === 'paid'}>{formatVnd(share.amount_vnd)}</p>

	{#if unpaid}
		{#if payment?.method === 'vietqr' && payment.vietqr !== null}
			<QrCode value={payment.vietqr.payload} label="Mã VietQR trả {bill.creditor.display_name}" />
			<p class="how">Mở app ngân hàng → Quét mã. Số tiền và nội dung đã điền sẵn.</p>
			<CopyField label="Ngân hàng" value={payment.vietqr.bank.short_name} />
			<CopyField label="Số tài khoản" value={payment.vietqr.account_no} />
			<CopyField label="Chủ tài khoản" value={payment.vietqr.account_name} />
			<CopyField label="Nội dung" value={payment.memo} />
		{:else if payment?.method === 'image' && payment.image_url !== null}
			<img
				class="qr"
				src={payment.image_url}
				alt="Mã QR nhận tiền của {bill.creditor.display_name}"
			/>
			<p class="how">Quét mã rồi nhập số tiền và nội dung bên dưới.</p>
			<CopyField
				label="Số tiền"
				value={String(payment.amount_vnd)}
				display={formatVnd(payment.amount_vnd)}
			/>
			<CopyField label="Nội dung" value={payment.memo} />
		{:else if failed}
			<p class="how">Chưa tải được mã thanh toán. Hỏi {bill.creditor.display_name} số tài khoản.</p>
		{:else}
			<p class="how">Đang tải mã…</p>
		{/if}
		<button type="button" class="primary" disabled={busy} onclick={() => onstatus('paid')}>
			Đã trả
		</button>
	{:else if share.status === 'paid' && bill.state !== 'voided'}
		<button type="button" class="link" disabled={busy} onclick={() => onstatus('unpaid')}>
			Chưa trả? Đánh dấu lại
		</button>
	{/if}
</section>

<style>
	.pay {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	h2 {
		margin: 0;
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	.amount {
		margin: 0 0 var(--space-2);
		font-size: var(--text-hero);
		font-weight: 800;
		letter-spacing: -0.02em;
		color: var(--c-owe);
	}
	.amount.paid {
		color: var(--c-court);
	}
	.how {
		margin: 0;
		text-align: center;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.qr {
		image-rendering: pixelated; /* a QR is hard-edged; smoothing blurs upscaled screenshots */
		align-self: center;
		max-width: 280px;
		width: 100%;
		border-radius: var(--radius-sm);
	}
	.primary {
		margin-top: var(--space-2);
	}
	.link {
		align-self: flex-start;
	}
</style>
