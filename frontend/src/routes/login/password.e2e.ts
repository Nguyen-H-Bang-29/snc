import { expect, test } from '@playwright/test';
import { key, me, problem, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('password in the same field signs in and returns to ?next', async ({ page }) => {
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
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByLabel('Mật khẩu hoặc mã 6 số').fill('hunter2hunter2');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();
	await expect(page).toHaveURL(/\/tree$/);
	expect(calls.find((c) => c.path === '/api/auth/password/login')?.body).toEqual({
		email: 'm@example.com',
		password: 'hunter2hunter2'
	});
	expect(calls.some((c) => c.path === '/api/auth/otp/verify')).toBe(false);
});

test('wrong credentials get one generic message', async ({ page }) => {
	await page.route('**/api/auth/password/login', (r) =>
		r.fulfill(problem(400, 'credentials_invalid'))
	);
	await page.goto('/login');
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByLabel('Mật khẩu hoặc mã 6 số').fill('wrong password');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();
	await expect(page.getByRole('alert')).toHaveText('Email hoặc mật khẩu không đúng.');
});

test('a code goes to otp/verify, a password to password/login, whatever was requested', async ({
	page
}) => {
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'POST /api/auth/otp/request':
				return { status: 204 };
			case 'POST /api/auth/password/login':
				return { json: { me: me(), is_new: false } };
		}
		return undefined;
	});
	await page.goto('/login');
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByRole('button', { name: 'Gửi mã qua email' }).click();
	const field = page.getByLabel('Mật khẩu hoặc mã 6 số');
	const submit = page.getByRole('button', { name: 'Đăng nhập' });
	await field.fill('12345');
	await expect(submit).toBeDisabled(); // a code being typed
	await field.fill('1234567');
	await expect(submit).toBeDisabled(); // too short for a password too
	await field.fill('hunter2hunter2'); // changed their mind: password
	await submit.click();
	await expect(page).toHaveURL(/\/$/);
	expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual([
		'/api/auth/otp/request',
		'/api/auth/password/login'
	]);
});
