<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';

	/** DisplayName in the contract: 1–40 characters after trimming. */
	const MAX = 40;

	interface Props {
		current: string;
		submitLabel: string;
		onsaved: (me: Schemas['Me']) => Promise<void> | void;
	}

	let { current, submitLabel, onsaved }: Props = $props();

	// Initial value only: the form owns the draft from here on.
	// svelte-ignore state_referenced_locally
	let name = $state(current);
	let busy = $state(false);
	let message = $state<string | null>(null);
	const trimmed = $derived(name.trim());

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		busy = true;
		message = null;
		try {
			await onsaved(await unwrap(api.PATCH('/me', { body: { display_name: trimmed } })));
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit}>
	<label for="display-name">Tên hiển thị</label>
	<input
		id="display-name"
		type="text"
		autocomplete="nickname"
		maxlength={MAX}
		required
		bind:value={name}
	/>
	<button
		type="submit"
		class="primary"
		disabled={busy || trimmed.length === 0 || [...trimmed].length > MAX}
	>
		{busy ? 'Đang lưu…' : submitLabel}
	</button>
</form>
{#if message}<p class="error" role="alert">{message}</p>{/if}
