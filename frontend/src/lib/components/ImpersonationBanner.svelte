<script lang="ts">
	import { goto, invalidateAll } from '$app/navigation';
	import { errorMessage } from '#lib/api/messages.js';
	import { endImpersonation } from '#lib/impersonation.js';
	import { session } from '#lib/session.svelte.js';

	let busy = $state(false);
	let message = $state<string | null>(null);

	const me = $derived(session.me);

	// A10: one tap out, back to the manager's own account where they started (the tree).
	async function leave(): Promise<void> {
		busy = true;
		message = null;
		try {
			const ended = await endImpersonation();
			if (ended.kind === 'actor') await goto('/tree', { replaceState: true, invalidateAll: true });
			else if (ended.kind === 'signed_out') await goto('/login', { replaceState: true });
			else await invalidateAll();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

{#if me?.impersonated_by}
	<div class="banner" role="status">
		<p>
			Đang xem với tư cách <strong>{me.display_name}</strong>
			{#if message}<span class="err">· {message}</span>{/if}
		</p>
		<button type="button" disabled={busy} onclick={leave}>Thoát</button>
	</div>
{/if}

<style>
	.banner {
		position: sticky;
		top: 0;
		z-index: 10;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		padding: calc(var(--space-2) + env(safe-area-inset-top)) var(--space-4) var(--space-2);
		background: var(--c-owe);
		color: #fff;
		box-shadow: 0 2px 8px rgb(0 0 0 / 0.15);
	}
	p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.3;
	}
	strong {
		font-weight: 800;
	}
	.err {
		font-weight: 600;
	}
	button {
		flex: none;
		min-height: var(--tap);
		padding: 0 var(--space-4);
		border: 2px solid #fff;
		border-radius: 999px;
		background: transparent;
		color: #fff;
		font: inherit;
		font-weight: 800;
	}
	button:active {
		background: rgb(255 255 255 / 0.2);
	}
</style>
