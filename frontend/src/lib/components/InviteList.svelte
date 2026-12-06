<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { formatDateTime } from '#lib/format.js';

	interface Props {
		invites: readonly Schemas['Invite'][];
		onchanged: () => Promise<void>;
	}

	let { invites, onchanged }: Props = $props();

	let busyId = $state<string | null>(null);
	let message = $state<string | null>(null);

	const STATUS: Record<Schemas['Invite']['status'], string> = {
		pending: 'Đang chờ',
		redeemed: 'Đã tham gia',
		expired: 'Hết hạn',
		revoked: 'Đã huỷ'
	};

	async function revoke(id: string): Promise<void> {
		busyId = id;
		message = null;
		try {
			await unwrap(api.DELETE('/invites/{id}', { params: { path: { id } } }));
			await onchanged();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busyId = null;
		}
	}
</script>

{#if invites.length === 0}
	<p class="muted">Bạn chưa mời ai.</p>
{:else}
	<ul>
		{#each invites as invite (invite.id)}
			<li>
				<div class="main">
					{#if invite.redeemed_by}
						<span class="who">{invite.redeemed_by.display_name}</span>
					{:else}
						<span class="who muted">Link mời</span>
					{/if}
					<span class="meta">
						{invite.placement === 'peer' ? 'Ngang hàng' : 'Dưới bạn'} ·
						{invite.status === 'redeemed' && invite.redeemed_at
							? formatDateTime(invite.redeemed_at)
							: `hết hạn ${formatDateTime(invite.expires_at)}`}
					</span>
				</div>
				<span class="status {invite.status}">{STATUS[invite.status]}</span>
				{#if invite.status === 'pending'}
					<button
						type="button"
						class="link"
						disabled={busyId !== null}
						onclick={() => revoke(invite.id)}
					>
						Huỷ
					</button>
				{/if}
			</li>
		{/each}
	</ul>
{/if}
{#if message}<p class="error" role="alert">{message}</p>{/if}

<style>
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		min-height: 56px;
		border-top: 1px solid var(--c-line);
	}
	li:first-child {
		border-top: 0;
	}
	.main {
		display: flex;
		flex-direction: column;
		flex: 1;
		min-width: 0;
	}
	.who {
		font-weight: 700;
	}
	.meta {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
	}
	.muted {
		color: var(--c-ink-soft);
	}
	p.muted {
		margin: 0;
	}
	.status {
		padding: 0 var(--space-2);
		border-radius: 999px;
		font-size: var(--text-xs);
		font-weight: 700;
		background: var(--c-line);
		color: var(--c-ink-soft);
	}
	.status.pending {
		background: var(--c-owe-soft);
		color: var(--c-owe);
	}
	.status.redeemed {
		background: var(--c-court-soft);
		color: var(--c-court);
	}
</style>
