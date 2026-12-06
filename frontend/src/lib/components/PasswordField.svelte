<script lang="ts">
	import { PASSWORD_MAX, PASSWORD_MIN } from '#lib/password.js';

	interface Props {
		id: string;
		label: string;
		value: string;
		/** "current-password" for sign-in, "new-password" when setting one (password managers rely on it). */
		autocomplete: 'current-password' | 'new-password';
	}

	let { id, label, value = $bindable(), autocomplete }: Props = $props();
	let show = $state(false);
	const isNew = $derived(autocomplete === 'new-password');
</script>

<label for={id}>{label}</label>
<div class="field">
	<input
		{id}
		type={show ? 'text' : 'password'}
		{autocomplete}
		minlength={isNew ? PASSWORD_MIN : undefined}
		maxlength={PASSWORD_MAX}
		required
		bind:value
	/>
	<button
		type="button"
		class="eye"
		aria-pressed={show}
		aria-label={show ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
		onclick={() => (show = !show)}
	>
		{show ? 'Ẩn' : 'Hiện'}
	</button>
</div>

<style>
	.field {
		position: relative;
	}
	.field input {
		padding-right: 4.5rem;
	}
	.eye {
		position: absolute;
		top: 0;
		right: 0;
		height: 100%;
		min-width: var(--tap);
		padding: 0 var(--space-3);
		border: 0;
		background: none;
		color: var(--c-court);
		font: inherit;
		font-weight: 600;
	}
</style>
