<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		open: boolean;
		title: string;
		onclose: () => void;
		children: Snippet;
	}

	let { open, title, onclose, children }: Props = $props();
	let dialog: HTMLDialogElement | undefined;
	const titleId = `sheet-${Math.random().toString(36).slice(2)}`;

	// Native modal bottom sheet: focus trap, Esc and backdrop for free; focus lands on the first
	// focusable child, so put the default action first.
	$effect(() => {
		if (dialog === undefined) return;
		if (open && !dialog.open) dialog.showModal();
		else if (!open && dialog.open) dialog.close();
	});
</script>

<dialog bind:this={dialog} {onclose} aria-labelledby={titleId}>
	<h2 id={titleId}>{title}</h2>
	{@render children()}
</dialog>

<style>
	dialog {
		width: 100%;
		max-width: 560px;
		margin: auto auto 0;
		padding: var(--space-4) var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom));
		border: 0;
		border-radius: var(--radius-lg) var(--radius-lg) 0 0;
		background: var(--c-surface);
		color: var(--c-ink);
		box-shadow: 0 -8px 24px rgb(0 0 0 / 0.15);
	}
	dialog[open] {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	dialog::backdrop {
		background: rgb(0 0 0 / 0.35);
	}
	h2 {
		margin: 0;
		font-size: var(--text-lg);
		font-weight: 800;
	}
	dialog :global(.hint) {
		margin: 0 0 var(--space-2);
		color: var(--c-ink-soft);
		font-size: var(--text-sm);
	}
	dialog :global(.link) {
		align-self: center;
		min-height: var(--tap);
	}
</style>
