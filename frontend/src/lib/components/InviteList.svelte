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

	/** SPEC v0.23 §4 Invites: a link takes any number of joins while active. */
	const STATUS: Record<Schemas['Invite']['status'], string> = {
		active: 'Đang mở',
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
	<p class="muted">Bạn chưa tạo link mời nào.</p>
{:else}
	<ul>
		{#each invites as invite (invite.id)}
			<li>
				<div class="row">
					<span class="who" class:muted={invite.joined.length === 0}>
						{invite.joined.length === 0
							? 'Chưa ai tham gia'
							: `${String(invite.joined.length)} người đã tham gia`}
					</span>
					<!-- Revoking only stops further joins; those who joined stay members. -->
					{#if invite.status === 'active'}
						<button
							type="button"
							class="link"
							disabled={busyId !== null}
							onclick={() => revoke(invite.id)}
						>
							Huỷ link
						</button>
					{/if}
				</div>
				<p class="meta">
					<span class="status {invite.status}">{STATUS[invite.status]}</span>
					{invite.placement === 'peer' ? 'Ngang hàng' : 'Dưới bạn'}{invite.status === 'active'
						? ` · hết hạn ${formatDateTime(invite.expires_at)}`
						: ''}
				</p>
				{#if invite.joined.length > 0}
					<ol class="joined" aria-label="Đã tham gia qua link này">
						{#each invite.joined as j (j.user.id)}
							<li>
								<span>{j.user.display_name}</span>
								<time datetime={j.joined_at}>{formatDateTime(j.joined_at)}</time>
							</li>
						{/each}
					</ol>
				{/if}
			</li>
		{/each}
	</ul>
{/if}
{#if message}<p class="error" role="alert">{message}</p>{/if}

<style>
	ul,
	ol {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	ul > li {
		border-top: 1px solid var(--c-line);
	}
	ul > li:first-child {
		border-top: 0;
	}
	ul > li {
		padding: var(--space-1) 0 var(--space-3);
	}
	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-2);
		min-height: var(--tap);
	}
	.joined {
		margin-top: var(--space-2);
		padding-left: var(--space-3);
		border-left: 2px solid var(--c-line);
	}
	.joined li {
		display: flex;
		justify-content: space-between;
		gap: var(--space-3);
		padding: var(--space-1) 0;
	}
	.joined time {
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
		font-variant-numeric: tabular-nums;
	}
	.who {
		font-weight: 700;
	}
	.meta {
		display: flex;
		align-items: baseline;
		gap: var(--space-2);
		margin: 0;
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
		flex: none;
		white-space: nowrap;
		padding: 0 var(--space-2);
		border-radius: 999px;
		font-size: var(--text-xs);
		font-weight: 700;
		background: var(--c-line);
		color: var(--c-ink-soft);
	}
	.status.active {
		background: var(--c-court-soft);
		color: var(--c-court);
	}
</style>
