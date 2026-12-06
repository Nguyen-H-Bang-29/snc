<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import BankPicker from './BankPicker.svelte';

	interface Props {
		banks: readonly Schemas['Bank'][];
		current: Schemas['BankAccount'] | null;
		onsaved: (me: Schemas['Me']) => void;
	}

	let { banks, current, onsaved }: Props = $props();

	// svelte-ignore state_referenced_locally
	let bin = $state<string | null>(current?.bin ?? null);
	// svelte-ignore state_referenced_locally
	let accountNo = $state(current?.account_no ?? '');
	// svelte-ignore state_referenced_locally
	let accountName = $state(current?.account_name ?? '');
	let busy = $state(false);
	let message = $state<string | null>(null);

	const noOk = $derived(/^[0-9A-Za-z]{1,19}$/.test(accountNo.trim()));
	const nameOk = $derived(accountName.trim().length >= 1 && accountName.trim().length <= 50);

	async function submit(e: SubmitEvent): Promise<void> {
		e.preventDefault();
		if (bin === null) return;
		busy = true;
		message = null;
		try {
			const bank = { bin, account_no: accountNo.trim(), account_name: accountName.trim() };
			onsaved(await unwrap(api.PATCH('/me', { body: { bank } })));
		} catch (err: unknown) {
			message = errorMessage(err);
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit}>
	<BankPicker {banks} bind:value={bin} />
	<label for="acct-no">Số tài khoản</label>
	<input
		id="acct-no"
		type="text"
		inputmode="numeric"
		autocomplete="off"
		maxlength="19"
		required
		aria-invalid={accountNo !== '' && !noOk}
		bind:value={accountNo}
	/>
	<label for="acct-name">Tên chủ tài khoản</label>
	<input
		id="acct-name"
		type="text"
		autocomplete="name"
		maxlength="50"
		required
		placeholder="NGUYEN VAN A"
		bind:value={accountName}
	/>
	<p class="hint">Ghi như trên thẻ; hệ thống tự bỏ dấu và viết hoa.</p>
	<button type="submit" class="primary" disabled={busy || bin === null || !noOk || !nameOk}>
		{busy ? 'Đang lưu…' : 'Lưu tài khoản'}
	</button>
	{#if message}<p class="error" role="alert">{message}</p>{/if}
</form>

<style>
	.hint {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
</style>
