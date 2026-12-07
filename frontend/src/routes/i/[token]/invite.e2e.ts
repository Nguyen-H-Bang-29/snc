import { expect, test } from '@playwright/test';
import { key, me, problem, stubApi } from '../../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('OTP join: invite token sent, then confirm display name, then home', async ({ page }) => {
	let joined = false;
	let name = 'new';
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/otp/request':
				return { status: 204 };
			case 'POST /api/auth/otp/verify':
				joined = true;
				return { json: { me: me({ display_name: name }), is_new: true } };
			case 'GET /api/me':
				return joined
					? { json: me({ display_name: name }) }
					: {
							status: 401,
							json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
						};
			case 'PATCH /api/me':
				name = 'Ngọc';
				return { json: me({ display_name: name }) };
		}
		// invites/lookup still 501 on the backend: the page degrades.
	});

	await page.goto('/i/tok123');
	await expect(page.getByText('Bạn được mời tham gia SNC.')).toBeVisible();
	await page.getByLabel('Email').fill('new@example.com');
	await page.getByRole('button', { name: 'Gửi mã qua email' }).click();
	await page.getByLabel(/hoặc mã 6 số/).fill('123456');
	await page.getByRole('button', { name: 'Tham gia' }).click();

	await expect(page).toHaveURL(/\/welcome$/);
	await expect(page.getByLabel('Tên hiển thị')).toHaveValue('new');
	await page.getByLabel('Tên hiển thị').fill('Ngọc');
	await page.getByRole('button', { name: 'Tiếp tục' }).click();
	await expect(page).toHaveURL(/\/$/);
	await expect(page.getByText('Chào,')).toContainText('Ngọc');

	expect(calls.filter((c) => c.method !== 'GET').map((c) => c.body)).toEqual([
		{ email: 'new@example.com', invite_token: 'tok123' },
		{ email: 'new@example.com', code: '123456', invite_token: 'tok123' },
		{ display_name: 'Ngọc' }
	]);
});

test('password signup with the invite token', async ({ page }) => {
	let joined = false;
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/password/signup':
				joined = true;
				return { status: 201, json: { me: me(), is_new: true } };
			case 'GET /api/me':
				return joined ? { json: me() } : undefined;
		}
	});
	await page.goto('/i/tok123');
	await page.getByLabel('Email').fill('new@example.com');
	await page.getByLabel(/hoặc mã 6 số/).fill('short');
	await expect(page.getByRole('button', { name: 'Tham gia' })).toBeDisabled();
	await page.getByLabel(/hoặc mã 6 số/).fill('a long passphrase');
	await page.getByRole('button', { name: 'Tạo tài khoản' }).click();
	await expect(page).toHaveURL(/\/welcome$/);
	expect(calls.find((c) => c.path === '/api/auth/password/signup')?.body).toEqual({
		email: 'new@example.com',
		password: 'a long passphrase',
		invite_token: 'tok123'
	});
});

test('existing email on signup is told to sign in', async ({ page }) => {
	await page.route('**/api/auth/password/signup', (r) => r.fulfill(problem(409, 'email_taken')));
	await page.goto('/i/tok123');
	await page.getByLabel('Email').fill('old@example.com');
	await page.getByLabel(/hoặc mã 6 số/).fill('a long passphrase');
	await page.getByRole('button', { name: 'Tạo tài khoản' }).click();
	await expect(page.getByRole('alert')).toHaveText('Email này đã có tài khoản. Hãy đăng nhập.');
});

test('shows the inviter when lookup is available', async ({ page }) => {
	await stubApi(page, (req) =>
		key(req) === 'GET /api/invites/lookup/tok123'
			? {
					json: {
						inviter: { id: 'u1', display_name: 'Lan', active: true },
						expires_at: '2026-12-13T00:00:00Z'
					}
				}
			: undefined
	);
	await page.goto('/i/tok123');
	await expect(page.getByText('Lan')).toBeVisible();
});

test('an existing member using an invite is just signed in, no welcome (SPEC v0.18 Groups)', async ({
	page
}) => {
	// Their own group's account: the server signs them in and leaves the invite unredeemed.
	let signedIn = false;
	await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/otp/request':
				return { status: 204 };
			case 'POST /api/auth/otp/verify':
				signedIn = true;
				return { json: { me: me({ display_name: 'Hà' }), is_new: false } };
			case 'GET /api/me':
				return signedIn
					? { json: me({ display_name: 'Hà' }) }
					: {
							status: 401,
							json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
						};
		}
	});
	await page.goto('/i/tok123');
	await page.getByLabel('Email').fill('ha@example.com');
	await page.getByRole('button', { name: 'Gửi mã qua email' }).click();
	await page.getByLabel(/hoặc mã 6 số/).fill('123456');
	await page.getByRole('button', { name: 'Tham gia' }).click();
	await expect(page).toHaveURL(/\/$/);
	await expect(page.getByText('Chào,')).toContainText('Hà');
});
