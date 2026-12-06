<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import BillForm from '#lib/components/BillForm.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { billFormFrom, missingPeople } from '#lib/bills.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const me = $derived({ id: data.me.id, display_name: data.me.display_name, active: true });
	const initial = $derived(billFormFrom(data.bill, data.users, me));
	const missing = $derived(
		missingPeople(
			data.bill.shares.map((s) => s.debtor),
			data.users,
			me
		)
	);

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
	{#if missing.length > 0}
		<p class="missing" role="note">
			{missing.join(', ')} không còn là thành viên nên đã bị bỏ khỏi hoá đơn{data.bill.split ===
			'exact'
				? '; tổng tiền giảm theo'
				: ''}. Kiểm tra lại trước khi lưu.
		</p>
	{/if}
	{#key initial}
		<BillForm {initial} creditorId={data.me.id} submitLabel="Lưu" onsubmit={save} />
	{/key}
</main>

<style>
	.missing {
		margin: 0 0 var(--space-3);
		color: var(--c-owe);
		font-weight: 600;
	}
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
</style>
