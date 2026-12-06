import { expect, test } from '@playwright/test';
import { key, me, problem, stubApi } from '../../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('valid link: set a password and land signed in', async ({ page }) => {
	let done = false;
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/auth/password-reset/tok':
				return {
					json: { display_name: 'Huy', created_by: 'Minh', expires_at: '2026-12-07T00:00:00Z' }
				};
			case 'POST /api/auth/password-reset':
				done = true;
				return { json: { me: me({ display_name: 'Huy' }), is_new: false } };
			case 'GET /api/me':
				return done ? { json: me({ display_name: 'Huy' }) } : undefined;
		}
	});

	await page.goto('/r/tok');
	await expect(page.locator('main p').first()).toContainText('cho Huy. Link do Minh tạo');
	await page.getByLabel(/Mật khẩu mới/).fill('a long passphrase');
	await page.getByRole('button', { name: 'Lưu và đăng nhập' }).click();
	await expect(page).toHaveURL(/\/$/);
	expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
		token: 'tok',
		new_password: 'a long passphrase'
	});
});

test('policy rejection explains itself', async ({ page }) => {
	await page.route('**/api/auth/password-reset/tok', (r) =>
		r.fulfill({
			json: { display_name: 'Huy', created_by: 'Minh', expires_at: '2026-12-07T00:00:00Z' }
		})
	);
	await page.route('**/api/auth/password-reset', (r) =>
		r.fulfill(problem(422, 'validation_failed'))
	);
	await page.goto('/r/tok');
	await page.getByLabel(/Mật khẩu mới/).fill('password');
	await page.getByRole('button', { name: 'Lưu và đăng nhập' }).click();
	await expect(page.getByRole('alert')).toContainText('quá phổ biến');
});

test('invalid link shows a recovery hint instead of an error page', async ({ page }) => {
	await page.route('**/api/auth/password-reset/bad', (r) =>
		r.fulfill(problem(400, 'reset_invalid'))
	);
	await page.goto('/r/bad');
	await expect(page.getByRole('alert')).toContainText('Nhờ người quản lý bạn tạo link mới');
});
