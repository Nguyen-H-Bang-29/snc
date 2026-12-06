<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import BillForm from '#lib/components/BillForm.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { billFormFrom } from '#lib/bills.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const me = $derived({ id: data.me.id, display_name: data.me.display_name, active: true });
	const initial = $derived(billFormFrom(data.bill, data.users, me));

	async function save(draft: Schemas['BillDraft']): Promise<void> {
		await unwrap(api.PUT('/bills/{id}', { params: { path: { id: data.bill.id } }, body: draft }));
		await goto(`/bills/${data.bill.id}`, { replaceState: true, invalidateAll: true });
	}
</script>

<svelte:head>
	<title>Sửa hoá đơn · SNC</title>
</svelte:head>

<PageHeader title="Sửa hoá đơn #{data.bill.no}" />

<main>
	{#key initial}
		<BillForm {initial} creditorId={data.me.id} submitLabel="Lưu" onsubmit={save} />
	{/key}
</main>

<style>
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
</style>
