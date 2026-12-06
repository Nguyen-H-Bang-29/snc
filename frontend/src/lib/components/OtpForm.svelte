<script lang="ts">
	import { api, unwrap, type Schemas } from '#lib/api/client.js';
	import { errorMessage } from '#lib/api/messages.js';

	interface Props {
		/** Present on the invite page: lets a new email join (SPEC A2). */
		inviteToken?: string;
		submitLabel?: string;
		onsignedin: (result: Schemas['LoginResult']) => Promise<void> | void;
	}

	let { inviteToken, submitLabel = 'Đăng nhập', onsignedin }: Props = $props();

	/**
	 * SPEC v0.10: mail goes out after the 204, so the client can't know it arrived; resend is the
	 * recovery. The cooldown keeps people from burning the 5-sends/hour budget by tapping repeatedly.
	 */
	const RESEND_COOLDOWN_S = 30;

	let step = $state<'email' | 'code'>('email');
	let email = $state('');
	let code = $state('');
	let busy = $state(false);
	let message = $state<string | null>(null);
	let notice = $state<string | null>(null);
	let cooldown = $state(0);

	$effect(() => {
		if (cooldown <= 0) return;
		const timer = setTimeout(() => (cooldown -= 1), 1000);
		return () => clearTimeout(timer);
	});

	async function run(action: () => Promise<void>): Promise<void> {
		busy = true;
		message = null;
		notice = null;
		try {
			await action();
		} catch (e: unknown) {
			message = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	async function sendCode(): Promise<void> {
		await unwrap(
			api.POST('/auth/otp/request', { body: { email: email.trim(), invite_token: inviteToken } })
		);
		cooldown = RESEND_COOLDOWN_S;
	}

	function requestCode(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		return run(async () => {
			await sendCode();
			code = '';
			step = 'code';
		});
	}

	function resend(): Promise<void> {
		return run(async () => {
			await sendCode();
			notice = 'Đã gửi lại. Mã mới thay cho mã cũ.';
		});
	}

	function verifyCode(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		return run(async () => {
			const result = await unwrap(
				api.POST('/auth/otp/verify', {
					body: { email: email.trim(), code, invite_token: inviteToken }
				})
			);
			await onsignedin(result);
		});
	}

	function changeEmail(): void {
		step = 'email';
		message = null;
	}
</script>

{#if step === 'email'}
	<form onsubmit={requestCode}>
		<label for="email">Email</label>
		<input
			id="email"
			type="email"
			autocomplete="email"
			inputmode="email"
			required
			maxlength="254"
			bind:value={email}
		/>
		<button type="submit" class="primary" disabled={busy}>
			{busy ? 'Đang gửi…' : 'Gửi mã đăng nhập'}
		</button>
	</form>
{:else}
	<form onsubmit={verifyCode}>
		<p class="hint">
			Mã 6 số chỉ được gửi tới
			{#if inviteToken}<strong>{email}</strong> nếu lời mời còn hiệu lực.{:else}<strong>
					{email}
				</strong> nếu email này đã có tài khoản.{/if}
			Mã có hiệu lực 10 phút. Không thấy mã sau 1–2 phút? Xem thư rác hoặc gửi lại.
		</p>
		<label for="code">Mã đăng nhập</label>
		<input
			id="code"
			class="code"
			type="text"
			inputmode="numeric"
			autocomplete="one-time-code"
			pattern={'[0-9]{6}'}
			maxlength="6"
			required
			bind:value={code}
		/>
		<button type="submit" class="primary" disabled={busy || code.length !== 6}>
			{busy ? 'Đang kiểm tra…' : submitLabel}
		</button>
		<div class="pair">
			<button type="button" class="link" onclick={resend} disabled={busy || cooldown > 0}>
				{cooldown > 0 ? `Gửi lại mã (${cooldown}s)` : 'Gửi lại mã'}
			</button>
			<button type="button" class="link" onclick={changeEmail} disabled={busy}>Đổi email</button>
		</div>
	</form>
{/if}

{#if message}
	<p class="error" role="alert">{message}</p>
{:else if notice}
	<p class="notice" role="status">{notice}</p>
{/if}

<style>
	.code {
		letter-spacing: 0.4em;
		font-weight: 700;
		text-align: center;
	}
	.hint {
		margin: 0;
		color: var(--c-ink-soft);
	}
	.pair {
		display: flex;
		justify-content: space-between;
	}
	.notice {
		margin: 0;
		color: var(--c-court);
		font-weight: 600;
	}
</style>
