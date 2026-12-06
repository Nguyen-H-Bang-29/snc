<script lang="ts">
	import '#lib/styles/tokens.css';
	import ImpersonationBanner from '#lib/components/ImpersonationBanner.svelte';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
</script>

<ImpersonationBanner />
{@render children()}
