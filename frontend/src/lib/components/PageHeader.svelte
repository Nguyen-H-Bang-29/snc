<script lang="ts">
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	interface Props {
		title: string;
		back?: string;
		/** Pages whose content has its own <h1> (e.g. an event's title) demote this one. */
		level?: 'h1' | 'p';
	}

	let { title, back = '/', level = 'h1' }: Props = $props();
</script>

<header>
	<a href={back} class="back" aria-label="Quay lại">
		<ChevronLeft size={24} strokeWidth={2.25} aria-hidden="true" />
	</a>
	<svelte:element this={level} class="title">{title}</svelte:element>
</header>

<style>
	header {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		padding: calc(var(--space-2) + env(safe-area-inset-top)) var(--space-2) var(--space-2);
	}
	.back {
		display: grid;
		place-items: center;
		width: var(--tap);
		height: var(--tap);
		border-radius: 50%;
		color: var(--c-court);
		text-decoration: none;
	}
	.title {
		margin: 0;
		font-size: var(--text-lg);
		font-weight: 800;
	}
</style>
