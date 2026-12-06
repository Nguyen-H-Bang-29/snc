import { expect, test } from '@playwright/test';
import { key, me, problem, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('rename, then set a first password', async ({ page }) => {
	let current = me();
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: current };
			case 'PATCH /api/me':
				current = me({ display_name: 'Minh Anh' });
				return { json: current };
			case 'PUT /api/me/password':
				current = { ...current, has_password: true };
				return { status: 204 };
		}
	});

	await page.goto('/me');
	await page.getByRole('button', { name: 'Đổi tên' }).click();
	await page.getByLabel('Tên hiển thị').fill('  Minh Anh ');
	await page.getByRole('button', { name: 'Lưu' }).click();
	await expect(page.getByText('Đã đổi tên.')).toBeVisible();
	await expect(page.locator('.name')).toHaveText('Minh Anh');

	await page.getByRole('button', { name: 'Đặt mật khẩu' }).click();
	await expect(page.getByLabel('Mật khẩu hiện tại')).toHaveCount(0); // none set yet
	await page.getByLabel(/Mật khẩu mới/).fill('a long passphrase');
	await page.getByRole('button', { name: 'Đặt mật khẩu' }).last().click();
	await expect(page.getByText('Đã lưu mật khẩu.')).toBeVisible();

	expect(calls.filter((c) => c.method !== 'GET').map((c) => c.body)).toEqual([
		{ display_name: 'Minh Anh' },
		{ new_password: 'a long passphrase' }
	]);
});

test('changing a password requires the current one', async ({ page }) => {
	await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me({ has_password: true }) };
		}
	});
	await page.route('**/api/me/password', (r) => r.fulfill(problem(400, 'credentials_invalid')));
	await page.goto('/me');
	await page.getByRole('button', { name: 'Đổi', exact: true }).click();
	await page.getByLabel('Mật khẩu hiện tại').fill('wrong one');
	await page.getByLabel(/Mật khẩu mới/).fill('a long passphrase');
	await page.getByRole('button', { name: 'Đổi mật khẩu' }).click();
	await expect(page.getByRole('alert')).toHaveText('Mật khẩu hiện tại không đúng.');
});

test('sign out ends the session and lands on login', async ({ page }) => {
	let signedIn = true;
	await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return signedIn
					? { json: me() }
					: {
							status: 401,
							json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
						};
			case 'POST /api/auth/logout':
				signedIn = false;
				return { status: 204 };
		}
	});
	await page.goto('/me');
	await page.getByRole('button', { name: 'Đăng xuất' }).click();
	await expect(page).toHaveURL(/\/login$/);
});
