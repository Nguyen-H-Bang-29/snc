<script lang="ts">
	interface Props {
		label: string;
		value: string;
		/** Shown instead of value (e.g. "120.000 ₫" while copying "120000"). */
		display?: string;
	}

	let { label, value, display }: Props = $props();
	let copied = $state(false);

	async function copy(): Promise<void> {
		try {
			await navigator.clipboard.writeText(value);
			copied = true;
			setTimeout(() => (copied = false), 1500);
		} catch {
			copied = false;
		}
	}
</script>

<div class="field">
	<span class="label">{label}</span>
	<span class="value">{display ?? value}</span>
	<button
		type="button"
		class="secondary small"
		onclick={copy}
		aria-label="Sao chép {label.toLowerCase()}"
	>
		{copied ? 'Đã chép' : 'Chép'}
	</button>
</div>

<style>
	.field {
		display: grid;
		grid-template-columns: 1fr auto;
		grid-template-areas: 'label button' 'value button';
		align-items: center;
		gap: 0 var(--space-3);
		padding: var(--space-2) 0;
		border-top: 1px solid var(--c-line);
	}
	.label {
		grid-area: label;
		font-size: var(--text-xs);
		color: var(--c-ink-soft);
	}
	.value {
		grid-area: value;
		font-weight: 700;
		font-variant-numeric: tabular-nums;
		word-break: break-all;
	}
	.small {
		grid-area: button;
		min-height: var(--tap);
		padding: 0 var(--space-4);
	}
</style>
