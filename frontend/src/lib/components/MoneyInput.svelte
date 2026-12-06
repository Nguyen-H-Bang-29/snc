<script lang="ts">
	import type { HTMLInputAttributes } from 'svelte/elements';
	import { caretAfterDigits, parseVnd, typedVnd } from '#lib/bills.js';

	interface Props extends Omit<HTMLInputAttributes, 'value' | 'type' | 'inputmode' | 'oninput'> {
		/** Grouped text, e.g. "120.000"; parse with parseVnd. */
		value: string;
	}

	let { value = $bindable(), ...rest }: Props = $props();

	/** Regroup on every keystroke and keep the caret after the same digit. */
	function oninput(e: Event & { currentTarget: HTMLInputElement }): void {
		const el = e.currentTarget;
		const raw = el.value;
		const caret = el.selectionStart ?? raw.length;
		const next = typedVnd(raw);
		const k = next !== '' && /k\s*$/i.test(raw);
		const digitsBefore = raw
			.slice(0, caret)
			.replace(/\D/g, '')
			.replace(/^0+(?=\d)/, '').length;
		el.value = next;
		value = next;
		const at = k ? next.length : caretAfterDigits(next, digitsBefore);
		el.setSelectionRange(at, at);
	}
</script>

<input
	{...rest}
	type="text"
	inputmode="numeric"
	autocomplete="off"
	aria-invalid={value !== '' && parseVnd(value) === undefined}
	{value}
	{oninput}
/>
