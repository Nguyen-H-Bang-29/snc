<script lang="ts" generics="T extends string | number">
	interface Props {
		name: string;
		legend: string;
		options: readonly { value: T; label: string }[];
		value: T;
	}

	let { name, legend, options, value = $bindable() }: Props = $props();
</script>

<fieldset>
	<legend>{legend}</legend>
	<div class="chips" style:--n={options.length}>
		{#each options as o (o.value)}
			<label class="chip">
				<input type="radio" {name} value={o.value} bind:group={value} />
				{o.label}
			</label>
		{/each}
	</div>
</fieldset>

<style>
	fieldset {
		margin: 0;
		padding: 0;
		border: 0;
	}
	legend {
		margin-bottom: var(--space-2);
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--c-ink-soft);
	}
	.chips {
		display: grid;
		grid-template-columns: repeat(var(--n), 1fr);
		gap: var(--space-2);
	}
	.chip {
		position: relative;
		display: grid;
		place-items: center;
		min-height: var(--tap);
		border-radius: 999px;
		box-shadow: inset 0 0 0 2px var(--c-line);
		background: var(--c-surface);
		color: var(--c-ink);
		font-weight: 600;
		cursor: pointer;
	}
	.chip input {
		position: absolute;
		opacity: 0;
		pointer-events: none;
	}
	.chip:has(input:checked) {
		background: var(--c-court);
		box-shadow: none;
		color: #fff;
	}
	.chip:has(input:focus-visible) {
		outline: 3px solid var(--c-court);
		outline-offset: 2px;
	}
</style>
