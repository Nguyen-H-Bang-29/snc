<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { PAY_QR_MAX_BYTES, checkPayQr, qrCheckMessage } from '#lib/payQr.js';

	interface Props {
		onsaved: (me: Schemas['Me']) => void;
	}

	let { onsaved }: Props = $props();

	let picked = $state<{ bytes: Uint8Array; type: 'image/png' | 'image/jpeg'; url: string } | null>(
		null
	);
	let busy = $state(false);
	let message = $state<string | null>(null);

	// Revoke the preview's object URL when it is replaced or the form goes away.
	$effect(() => {
		const url = picked?.url;
		return () => {
			if (url !== undefined) URL.revokeObjectURL(url);
		};
	});

	async function choose(e: Event): Promise<void> {
		message = null;
		picked = null;
		const file = (e.currentTarget as HTMLInputElement).files?.[0];
		if (file === undefined) return;
		// Don't read a huge file into memory just to reject it.
		if (file.size > PAY_QR_MAX_BYTES) {
			message = qrCheckMessage('too_large');
			return;
		}
		const bytes = new Uint8Array(await file.arrayBuffer());
		const check = checkPayQr(bytes);
		if (!check.ok) {
			message = qrCheckMessage(check.reason);
			return;
		}
		picked = {
			bytes,
			type: check.type,
			url: URL.createObjectURL(new Blob([bytes], { type: check.type }))
		};
	}

	async function upload(): Promise<void> {
		if (picked === null) return;
		busy = true;
		message = null;
		try {
			const { bytes, type } = picked;
			const me = await unwrap(
				api.PUT('/me/pay-qr', {
					// Raw image body (SPEC §6: the one non-JSON mutation; its type is not CORS-safelisted).
					body: bytes as unknown as string,
					bodySerializer: (b: unknown) => b as BodyInit,
					headers: { 'Content-Type': type }
				})
			);
			picked = null;
			onsaved(me);
		} catch (err: unknown) {
			message = errorMessage(err);
		} finally {
			busy = false;
		}
	}
</script>

<div class="qr-form">
	<label for="pay-qr">Chọn ảnh mã QR (PNG/JPEG, tối đa 1 MB)</label>
	<input id="pay-qr" type="file" accept="image/png,image/jpeg" onchange={choose} />
	{#if picked}
		<img src={picked.url} alt="Ảnh đã chọn" />
		<p class="hint">Chỉ phần mã QR được lưu, đã cắt và làm thẳng.</p>
		<button type="button" class="primary" disabled={busy} onclick={upload}>
			{busy ? 'Đang tải lên…' : 'Lưu ảnh'}
		</button>
	{/if}
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</div>

<style>
	.qr-form {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.hint {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	img {
		align-self: center;
		max-width: 240px;
		max-height: 240px;
		border-radius: var(--radius-sm);
		box-shadow: inset 0 0 0 1px var(--c-line);
	}
</style>
