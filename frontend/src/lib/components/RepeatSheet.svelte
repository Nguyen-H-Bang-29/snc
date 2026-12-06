<script lang="ts">
	import Sheet from './Sheet.svelte';
	import WeekChips from './WeekChips.svelte';

	/** SPEC B2 (v0.15): chips 1 / 4 / 8 / 12, default 4; the API takes any 1-12. */
	const OPTIONS = [1, 4, 8, 12].map((w) => ({ value: w, label: `${w} tuần` }));
	const DEFAULT_WEEKS = 4;

	interface Props {
		open: boolean;
		inSeries: boolean;
		busy: boolean;
		onconfirm: (weeks: number) => void;
		onclose: () => void;
	}

	let { open, inSeries, busy, onconfirm, onclose }: Props = $props();
	let weeks = $state(DEFAULT_WEEKS);
</script>

<Sheet {open} title="Lặp lại hằng tuần" {onclose}>
	<WeekChips name="repeat-weeks" legend="Số tuần" options={OPTIONS} bind:value={weeks} />
	<!-- The dialog focuses this on open (autofocus), so the default (4 weeks) is two taps away. -->
	<!-- svelte-ignore a11y_autofocus -->
	<button type="button" class="primary" autofocus disabled={busy} onclick={() => onconfirm(weeks)}>
		{busy ? 'Đang tạo…' : `Thêm ${weeks} tuần`}
	</button>
	<p class="hint">
		{inSeries
			? 'Thêm sau buổi cuối của chuỗi, cùng giờ, danh sách trống. Bạn là người tổ chức.'
			: 'Bắt đầu từ tuần sau, cùng giờ, danh sách trống. Bạn là người tổ chức.'}
	</p>
	<button type="button" class="link" onclick={onclose}>Thôi</button>
</Sheet>
