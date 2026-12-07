<script lang="ts">
	import '#lib/styles/tokens.css';
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.js';
	import ImpersonationBanner from '#lib/components/ImpersonationBanner.svelte';
	import { reauthOn401 } from '#lib/reauth.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	onMount(() => {
		api.use(reauthOn401);
		return () => api.eject(reauthOn401);
	});
</script>

<ImpersonationBanner />
{@render children()}
