<script lang="ts">
	interface Props {
		url: string;
		/** Message that goes with the link in Zalo/Messenger. */
		text: string;
		/** Shown above the link, e.g. who the link is for. */
		note?: string;
	}

	let { url, text, note }: Props = $props();

	let copied = $state(false);
	let failed = $state(false);
	const canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';

	async function copy(): Promise<void> {
		failed = false;
		try {
			await navigator.clipboard.writeText(url);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			failed = true; // clipboard blocked: the link stays selectable in the field
		}
	}

	async function share(): Promise<void> {
		try {
			await navigator.share({ text, url });
		} catch (e: unknown) {
			if (e instanceof DOMException && e.name === 'AbortError') return; // user closed the sheet
			await copy();
		}
	}
</script>

<div class="share">
	{#if note}<p class="note">{note}</p>{/if}
	<input
		type="url"
		readonly
		value={url}
		aria-label="Link chia sẻ"
		onfocus={(e) => e.currentTarget.select()}
	/>
	<div class="actions">
		{#if canShare}
			<button type="button" class="primary" onclick={share}>Chia sẻ</button>
		{/if}
		<button type="button" class={canShare ? 'secondary' : 'primary'} onclick={copy}>
			{copied ? 'Đã sao chép' : 'Sao chép'}
		</button>
	</div>
	{#if failed}<p class="error" role="alert">Không sao chép được, hãy chọn và sao chép link.</p>{/if}
</div>

<style>
	.share {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}
	.note {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--c-owe);
		font-weight: 600;
	}
	input {
		font-size: var(--text-sm) !important;
		font-family: ui-monospace, monospace;
	}
	.actions {
		display: grid;
		grid-auto-flow: column;
		grid-auto-columns: 1fr;
		gap: var(--space-2);
	}
</style>
