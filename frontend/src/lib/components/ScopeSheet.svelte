<script lang="ts">
	import type { EditScope } from '#lib/eventScope.js';
	import Sheet from './Sheet.svelte';

	interface Props {
		open: boolean;
		title: string;
		onchoose: (scope: EditScope) => void;
		onclose: () => void;
	}

	let { open, title, onchoose, onclose }: Props = $props();
</script>

<!-- SPEC B9: "this" first, so it gets focus as the default. -->
<Sheet {open} {title} {onclose}>
	<p class="hint">Sự kiện này lặp lại hằng tuần.</p>
	<button type="button" class="primary" onclick={() => onchoose('this')}>Chỉ buổi này</button>
	<button type="button" class="secondary" onclick={() => onchoose('following')}>
		Buổi này và các buổi sau
	</button>
	<button type="button" class="link" onclick={onclose}>Thôi</button>
</Sheet>
