<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';
	import { formatDateTime } from '#lib/format.js';
	import { startImpersonation } from '#lib/impersonation.js';
	import { session } from '#lib/session.svelte.js';
	import { goto } from '$app/navigation';
	import ShareLink from './ShareLink.svelte';

	interface Props {
		node: Schemas['TreeNode'];
		isMe: boolean;
		peer: boolean;
		/** Strict descendants, shown in the cut confirmation. */
		branchSize: number;
		/** Re-fetch the tree after a mutation. */
		onchanged: () => Promise<void>;
	}

	let { node, isMe, peer, branchSize, onchanged }: Props = $props();

	let open = $state(false);
	let confirming = $state(false);
	let busy = $state(false);
	let message = $state<string | null>(null);
	let reset = $state<Schemas['PasswordResetCreated'] | null>(null);

	const cut = $derived(node.revoked_at !== null);
	/** No nested impersonation and no reset links while impersonating (403 impersonation_forbidden). */
	const impersonating = $derived(session.me?.impersonated_by != null);
	const path = $derived({ params: { path: { id: node.id } } });

	async function act(action: () => Promise<unknown>, refresh = true): Promise<void> {
		busy = true;
		message = null;
		try {
			await action();
			confirming = false;
			if (refresh) await onchanged();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	const toggleCut = (): Promise<void> =>
		act(() => unwrap(api.POST(cut ? '/users/{id}/uncut' : '/users/{id}/cut', path)));

	const toggleInvite = (): Promise<void> =>
		act(() =>
			unwrap(api.PATCH('/users/{id}', { ...path, body: { can_invite: !node.can_invite } }))
		);

	// A10: act as this member; the layout banner shows from the next screen on.
	const impersonate = (): Promise<void> =>
		act(async () => {
			await startImpersonation(node.id);
			await goto('/', { invalidateAll: true });
		}, false);

	const createReset = (): Promise<void> =>
		act(async () => {
			reset = await unwrap(api.POST('/users/{id}/password-reset', path));
		}, false);
</script>

<li class:inactive={!node.active} style:--depth={Math.min(node.depth, 6)}>
	<button
		type="button"
		class="row"
		aria-expanded={node.can_manage ? open : undefined}
		disabled={!node.can_manage}
		onclick={() => (open = !open)}
	>
		<span class="name">
			{node.display_name}
			{#if isMe}<span class="you">(bạn)</span>{/if}
		</span>
		<span class="tags">
			{#if cut}<span class="tag cut">Đã cắt</span>
			{:else if !node.active}<span class="tag off">Mất quyền</span>{/if}
			{#if peer && node.invited_by}<span class="tag">
					mời bởi {node.invited_by.display_name}
				</span>{/if}
			{#if !node.can_invite}<span class="tag">không được mời</span>{/if}
		</span>
		{#if node.email}<span class="email">{node.email}</span>{/if}
	</button>

	{#if open}
		<div class="panel">
			<label class="switch">
				<input type="checkbox" checked={node.can_invite} disabled={busy} onchange={toggleInvite} />
				Được mời thành viên mới
			</label>

			{#if node.active && !isMe && !impersonating}
				<button type="button" class="primary" disabled={busy} onclick={impersonate}>
					Xem với tư cách {node.display_name}
				</button>
			{/if}

			{#if impersonating}
				<!-- reset links are refused while impersonating -->
			{:else if reset}
				<ShareLink
					url={reset.url}
					text="Link đặt lại mật khẩu SNC của bạn:"
					note="Chỉ gửi link này cho chính {node.display_name}: ai có link đều đăng nhập được vào tài khoản. Hết hạn {formatDateTime(
						reset.expires_at
					)}."
				/>
			{:else}
				<button
					type="button"
					class="secondary"
					disabled={busy || !node.active}
					onclick={createReset}
				>
					Tạo link đặt lại mật khẩu
				</button>
			{/if}

			{#if cut}
				<button type="button" class="secondary" disabled={busy} onclick={toggleCut}>
					Khôi phục {branchSize > 0 ? `cả nhánh (${branchSize + 1} người)` : ''}
				</button>
			{:else if confirming}
				<p class="warn">
					{branchSize > 0
						? `Cắt ${node.display_name} và ${branchSize} người bên dưới? Họ bị đăng xuất ngay.`
						: `Cắt ${node.display_name}? Người này bị đăng xuất ngay.`}
				</p>
				<div class="pair">
					<button
						type="button"
						class="secondary"
						disabled={busy}
						onclick={() => (confirming = false)}
					>
						Thôi
					</button>
					<button type="button" class="danger" disabled={busy} onclick={toggleCut}>
						Xác nhận cắt
					</button>
				</div>
			{:else}
				<button type="button" class="danger" disabled={busy} onclick={() => (confirming = true)}>
					Cắt {branchSize > 0 ? 'nhánh' : 'thành viên'}
				</button>
			{/if}

			{#if message}<p class="error" role="alert">{message}</p>{/if}
		</div>
	{/if}
</li>

<style>
	li {
		padding-left: calc(var(--depth) * 14px);
	}
	.row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: var(--space-1) var(--space-2);
		width: 100%;
		min-height: 52px;
		padding: var(--space-2) var(--space-3);
		border: 0;
		border-left: 3px solid var(--c-court-soft);
		background: transparent;
		color: inherit;
		font: inherit;
		text-align: left;
	}
	.row:not(:disabled) {
		cursor: pointer;
		border-left-color: var(--c-court);
	}
	.row:not(:disabled):active {
		background: var(--c-court-soft);
	}
	.name {
		font-weight: 700;
	}
	.you {
		font-weight: 500;
		color: var(--c-ink-soft);
	}
	.tags {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-1);
	}
	.tag {
		padding: 0 var(--space-2);
		border-radius: 999px;
		background: var(--c-line);
		color: var(--c-ink-soft);
		font-size: var(--text-xs);
		font-weight: 600;
	}
	.cut {
		background: var(--c-danger-soft);
		color: var(--c-danger);
	}
	.email {
		flex-basis: 100%;
		font-size: var(--text-sm);
		color: var(--c-ink-soft);
		overflow-wrap: anywhere;
	}
	.inactive .name {
		color: var(--c-muted);
	}
	.panel {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
		margin: 0 0 var(--space-3) var(--space-3);
		padding: var(--space-3);
		border-radius: var(--radius-sm);
		background: var(--c-surface);
		box-shadow: var(--shadow-card);
	}
	.switch {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		min-height: var(--tap);
		color: var(--c-ink);
		font-size: var(--text-base);
		font-weight: 500;
	}
	.switch input {
		width: 22px;
		height: 22px;
		accent-color: var(--c-court);
	}
	.warn {
		margin: 0;
		font-weight: 600;
		color: var(--c-danger);
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: var(--space-2);
	}
</style>
