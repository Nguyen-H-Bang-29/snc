import { expect, test } from '@playwright/test';
import { key, me, problem, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('password sign-in returns to ?next and remembers the method', async ({ page }) => {
	let signedIn = false;
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/password/login':
				signedIn = true;
				return { json: { me: me(), is_new: false } };
			case 'GET /api/me':
				return signedIn
					? { json: me() }
					: {
							status: 401,
							json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
						};
			case 'GET /api/tree':
				return { json: [] };
		}
	});

	await page.goto('/tree');
	await expect(page).toHaveURL(/\/login\?next=%2Ftree$/);
	await expect(page.getByRole('link', { name: /Google/ })).toHaveCount(0); // PUBLIC_GOOGLE_ENABLED off
	await page.getByRole('tab', { name: 'Mật khẩu' }).click();
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByLabel('Mật khẩu', { exact: true }).fill('hunter2hunter2');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();
	await expect(page).toHaveURL(/\/tree$/);
	expect(calls.find((c) => c.path === '/api/auth/password/login')?.body).toEqual({
		email: 'm@example.com',
		password: 'hunter2hunter2'
	});

	await page.goto('/login');
	await expect(page.getByRole('tab', { name: 'Mật khẩu' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
});

test('wrong credentials get one generic message', async ({ page }) => {
	await page.route('**/api/auth/password/login', (r) =>
		r.fulfill(problem(400, 'credentials_invalid'))
	);
	await page.goto('/login');
	await page.getByRole('tab', { name: 'Mật khẩu' }).click();
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByLabel('Mật khẩu', { exact: true }).fill('nope');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();
	await expect(page.getByRole('alert')).toHaveText('Email hoặc mật khẩu không đúng.');
});
