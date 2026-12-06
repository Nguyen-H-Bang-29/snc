<script lang="ts">
	import '#lib/styles/tokens.css';
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.js';
	import ImpersonationBanner from '#lib/components/ImpersonationBanner.svelte';
	import { reauthOnMutation } from '#lib/reauth.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	onMount(() => {
		api.use(reauthOnMutation);
		return () => api.eject(reauthOnMutation);
	});
</script>

<ImpersonationBanner />
{@render children()}
