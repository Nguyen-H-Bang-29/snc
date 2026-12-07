<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { formatDateTime } from '#lib/format.js';
	import ShareLink from './ShareLink.svelte';

	interface Props {
		/** Root has no parent, so it cannot place a peer (SPEC §4 Placement). */
		isRoot: boolean;
		/** Refresh the invite list. */
		oncreated?: () => Promise<void>;
	}

	let { isRoot, oncreated }: Props = $props();

	let placement = $state<Schemas['InvitePlacement']>('child');
	let created = $state<Schemas['InviteCreated'] | null>(null);
	let busy = $state(false);
	let message = $state<string | null>(null);

	async function create(): Promise<void> {
		busy = true;
		message = null;
		try {
			created = await unwrap(api.POST('/invites', { body: { placement } }));
			await oncreated?.();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

{#if created}
	<ShareLink url={created.url} text="Mời bạn tham gia SNC:" />
	<p class="meta">
		Nhiều người dùng được link này, đến {formatDateTime(created.invite.expires_at)} ·
		{created.invite.placement === 'peer' ? 'ngang hàng với bạn' : 'dưới bạn'}
	</p>
	<button type="button" class="link" onclick={() => (created = null)}>Tạo link khác</button>
{:else}
	{#if !isRoot}
		<fieldset>
			<legend>Người được mời sẽ ở</legend>
			<label class="choice">
				<input type="radio" name="placement" value="child" bind:group={placement} />
				Dưới bạn (bạn quản lý)
			</label>
			<label class="choice">
				<input type="radio" name="placement" value="peer" bind:group={placement} />
				Ngang hàng với bạn
			</label>
		</fieldset>
	{/if}
	<p class="meta before">
		Một link dùng được cho nhiều người trong 7 ngày: gửi vào nhóm chat là đủ.
	</p>
	<button type="button" class="primary" onclick={create} disabled={busy}>
		{busy ? 'Đang tạo…' : 'Tạo link mời'}
	</button>
{/if}

{#if message}<p class="error" role="alert">{message}</p>{/if}

<style>
	fieldset {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
		margin: 0 0 var(--space-3);
		padding: 0;
		border: 0;
	}
	legend {
		margin-bottom: var(--space-1);
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	.choice {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		min-height: var(--tap);
		font-size: var(--text-base);
		font-weight: 500;
		color: var(--c-ink);
	}
	.choice input {
		width: 20px;
		height: 20px;
		accent-color: var(--c-court);
	}
	.primary {
		width: 100%;
	}
	.meta.before {
		margin: 0 0 var(--space-3);
	}
	.meta {
		margin: var(--space-2) 0 0;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
</style>
