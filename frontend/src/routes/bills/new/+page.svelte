<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import BillForm from '#lib/components/BillForm.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { billFromEvent, blankBill, missingPeople } from '#lib/bills.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const me = $derived({ id: data.me.id, display_name: data.me.display_name, active: true });
	/** SPEC §4 invariant: no payment method → no bill; C1 shows a prompt instead of the form. */
	const canReceive = $derived(data.me.bank !== null || data.me.pay_qr_url !== null);
	const initial = $derived(
		data.event === null ? blankBill(data.users, me) : billFromEvent(data.event, data.users, me)
	);
	const missing = $derived(
		data.event === null
			? []
			: missingPeople(
					data.event.roster.filter((r) => r.status === 'going').map((r) => r.user),
					data.users,
					me
				)
	);
	const here = $derived(page.url.pathname + page.url.search);

	/** C6: `?remind=true` only when ticked; the server's default is false. */
	async function create(draft: Schemas['BillDraft'], remind: boolean): Promise<void> {
		const bill = await unwrap(
			api.POST('/bills', { params: { query: remind ? { remind: true } : {} }, body: draft })
		);
		await goto(`/bills/${bill.id}`, { replaceState: true });
	}
</script>

<svelte:head>
	<title>Tạo hoá đơn · SNC</title>
</svelte:head>

<PageHeader title="Tạo hoá đơn" />

<main>
	{#if !canReceive}
		<section class="card prompt">
			<h2>Thêm cách nhận tiền trước</h2>
			<p>Người nợ cần mã để chuyển khoản cho bạn: thêm tài khoản ngân hàng hoặc ảnh mã QR.</p>
			<a class="primary" href="/me/payment?next={encodeURIComponent(here)}">Thêm cách nhận tiền</a>
		</section>
	{:else}
		{#if data.event !== null}
			<p class="from">Từ sự kiện <a href="/events/{data.event.id}">{data.event.title}</a></p>
		{/if}
		{#if missing.length > 0}
			<p class="missing" role="note">
				Không thêm được {missing.join(', ')}: không còn là thành viên.
			</p>
		{/if}
		{#key initial}
			<BillForm
				{initial}
				creditorId={data.me.id}
				submitLabel="Tạo hoá đơn"
				withRemind
				onsubmit={create}
			/>
		{/key}
	{/if}
</main>

<style>
	main {
		max-width: 560px;
		margin: 0 auto;
		padding: 0 var(--space-4) calc(var(--space-8) + env(safe-area-inset-bottom));
	}
	.prompt {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}
	.prompt h2,
	.prompt p {
		margin: 0;
	}
	.prompt a {
		display: grid;
		place-items: center;
		text-decoration: none;
	}
	.missing {
		margin: 0 0 var(--space-3);
		color: var(--c-owe);
		font-weight: 600;
	}
	.from {
		margin: 0 0 var(--space-3);
		color: var(--c-ink-soft);
	}
</style>
