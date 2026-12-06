import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('invitee joins with email OTP carrying the invite token', async ({ page }) => {
	let joined = false;
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/otp/request':
				return { status: 204 };
			case 'POST /api/auth/otp/verify':
				joined = true;
				return { json: { me: me(), is_new: true } };
			case 'GET /api/me':
				return joined
					? { json: me() }
					: {
							status: 401,
							json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
						};
		}
		// invites/lookup is still 501 on the backend: the page must degrade, not fail.
	});

	await page.goto('/i/tok123');
	await expect(page.getByText('Bạn được mời tham gia SNC.')).toBeVisible();
	await page.getByLabel('Email').fill('new@example.com');
	await page.getByRole('button', { name: 'Gửi mã đăng nhập' }).click();
	await page.getByLabel('Mã đăng nhập').fill('123456');
	await page.getByRole('button', { name: 'Tham gia' }).click();

	await expect(page).toHaveURL(/\/$/);
	const posts = calls.filter((c) => c.method === 'POST');
	expect(posts.map((c) => c.body)).toEqual([
		{ email: 'new@example.com', invite_token: 'tok123' },
		{ email: 'new@example.com', code: '123456', invite_token: 'tok123' }
	]);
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
