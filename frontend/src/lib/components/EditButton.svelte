<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';

	/**
	 * Pencil-only edit affordance. The wording ("Đổi tên", "Đặt mật khẩu", "Sửa sự kiện") lives in
	 * the accessible name and the tooltip, so screens stay consistent while screen readers still
	 * hear what gets edited.
	 */
	type Props =
		| { label: string; href: string; onclick?: never; expanded?: never }
		| { label: string; href?: never; onclick: () => void; expanded?: boolean };

	let { label, href, onclick, expanded }: Props = $props();
</script>

{#if href !== undefined}
	<a class="edit" {href} aria-label={label} title={label}>
		<Pencil size={20} strokeWidth={2.25} aria-hidden="true" />
	</a>
{:else}
	<button
		type="button"
		class="edit"
		aria-label={label}
		title={label}
		aria-expanded={expanded}
		{onclick}
	>
		<Pencil size={20} strokeWidth={2.25} aria-hidden="true" />
	</button>
{/if}

<style>
	.edit {
		flex: none;
		display: grid;
		place-items: center;
		width: var(--tap);
		height: var(--tap);
		padding: 0;
		border: 0;
		border-radius: 50%;
		background: var(--c-court-soft);
		color: var(--c-court);
		cursor: pointer;
	}
	.edit:active,
	.edit[aria-expanded='true'] {
		background: var(--c-court);
		color: #fff;
	}
	.edit:focus-visible {
		outline: 3px solid var(--c-court);
		outline-offset: 2px;
	}
</style>
