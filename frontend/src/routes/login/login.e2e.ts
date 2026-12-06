import { expect, test } from '@playwright/test';
import { key, problem, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('email OTP sign-in lands on home', async ({ page }) => {
	let signedIn = false;
	const bodies: unknown[] = [];
	await page.route('**/api/**', async (route) => {
		const req = route.request();
		const path = new URL(req.url()).pathname;
		if (req.method() === 'POST')
			bodies.push({ path, body: req.postDataJSON() as unknown, ct: req.headers()['content-type'] });
		// A 401 first asks whether a lapsed impersonation can be ended (SPEC §4); here it can't.
		if (path === '/api/auth/impersonation/end')
			return route.fulfill(problem(409, 'not_impersonating'));
		if (path === '/api/auth/otp/request') return route.fulfill({ status: 204 });
		if (path === '/api/auth/otp/verify') {
			signedIn = true;
			return route.fulfill({ json: { me: {}, is_new: false } });
		}
		if (path === '/api/me' && signedIn) {
			return route.fulfill({
				json: {
					id: 'u2',
					display_name: 'Minh',
					email: 'm@example.com',
					email_verified: true,
					has_password: false,
					is_root: false,
					can_invite: true,
					bank: null,
					has_pay_qr: false,
					created_at: '2026-12-01T00:00:00Z',
					impersonated_by: null
				}
			});
		}
		if (path === '/api/me') {
			return route.fulfill({
				status: 401,
				contentType: 'application/problem+json',
				body: JSON.stringify({
					type: 'about:blank',
					title: 'Unauthenticated',
					status: 401,
					code: 'unauthenticated'
				})
			});
		}
		// Endpoints the backend hasn't shipped yet.
		return route.fulfill({
			status: 501,
			contentType: 'application/problem+json',
			body: JSON.stringify({
				type: 'about:blank',
				title: 'Not implemented',
				status: 501,
				code: 'not_implemented'
			})
		});
	});

	await page.goto('/');
	await expect(page).toHaveURL(/\/login$/);
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByRole('button', { name: 'Gửi mã qua email' }).click();
	await page.getByLabel('Mật khẩu hoặc mã 6 số').fill('123456');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();

	await expect(page).toHaveURL(/\/$/);
	await expect(page.getByText('Chào,')).toContainText('Minh');
	await expect(page.getByText('Chưa tải được công nợ.')).toBeVisible();
	await expect(page.getByText('Chưa tải được sự kiện.')).toBeVisible();
	expect(bodies).toEqual([
		{ path: '/api/auth/impersonation/end', body: null, ct: 'application/json' },
		{ path: '/api/auth/otp/request', body: { email: 'm@example.com' }, ct: 'application/json' },
		{
			path: '/api/auth/otp/verify',
			body: { email: 'm@example.com', code: '123456' },
			ct: 'application/json'
		}
	]);
});

test('wrong code shows the problem message', async ({ page }) => {
	await page.route('**/api/auth/otp/request', (r) => r.fulfill({ status: 204 }));
	await page.route('**/api/auth/otp/verify', (r) =>
		r.fulfill({
			status: 400,
			contentType: 'application/problem+json',
			body: JSON.stringify({
				type: 'about:blank',
				title: 'Bad code',
				status: 400,
				code: 'otp_invalid'
			})
		})
	);
	await page.goto('/login');
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByRole('button', { name: 'Gửi mã qua email' }).click();
	await page.getByLabel('Mật khẩu hoặc mã 6 số').fill('000000');
	await page.getByRole('button', { name: 'Đăng nhập' }).click();
	await expect(page.getByRole('alert')).toHaveText('Mã không đúng hoặc đã hết hạn.');
});

test('one form: no tabs, and Enter in the email field sends a code', async ({ page }) => {
	const calls = await stubApi(page, (req) =>
		key(req) === 'POST /api/auth/otp/request' ? { status: 204 } : undefined
	);
	await page.goto('/login');
	await expect(page.getByRole('tab')).toHaveCount(0);
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByLabel('Email').press('Enter');
	await expect(page.getByText(/chỉ được gửi tới/)).toBeVisible();
	await expect(page.getByLabel('Mật khẩu hoặc mã 6 số')).toBeFocused();
	expect(calls.filter((c) => c.path === '/api/auth/otp/request')).toHaveLength(1);
});
