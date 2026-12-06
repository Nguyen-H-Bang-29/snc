<script lang="ts">
	interface Props {
		title: string;
		back?: string;
	}

	let { title, back = '/' }: Props = $props();
</script>

<header>
	<a href={back} class="back" aria-label="Quay lại">‹</a>
	<h1>{title}</h1>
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
		font-size: 1.75rem;
		color: var(--c-court);
		text-decoration: none;
	}
	h1 {
		margin: 0;
		font-size: var(--text-lg);
		font-weight: 800;
	}
</style>
