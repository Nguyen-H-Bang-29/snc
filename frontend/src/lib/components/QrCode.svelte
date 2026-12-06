<script lang="ts">
	import { encode } from 'uqr';

	interface Props {
		/** Text to encode as-is (an EMVCo payload from the server; never rebuilt client-side, G1). */
		value: string;
		label: string;
	}

	let { value, label }: Props = $props();

	// One path of 1×1 squares instead of {@html}: nothing from the payload reaches the markup.
	const qr = $derived(encode(value, { ecc: 'M', border: 2 }));
	const d = $derived(
		qr.data.flatMap((row, y) => row.map((on, x) => (on ? `M${x} ${y}h1v1h-1z` : ''))).join('')
	);
</script>

<svg
	viewBox="0 0 {qr.size} {qr.size}"
	role="img"
	aria-label={label}
	shape-rendering="crispEdges"
	xmlns="http://www.w3.org/2000/svg"
>
	<rect width={qr.size} height={qr.size} fill="#fff" />
	<path {d} fill="#000" />
</svg>

<style>
	svg {
		display: block;
		width: min(100%, 280px);
		height: auto;
		margin: 0 auto;
		border-radius: var(--radius-sm);
	}
</style>
