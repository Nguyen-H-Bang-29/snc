import { expect, test } from '@playwright/test';
import { key, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('resend re-requests the code in place, then cools down', async ({ page }) => {
	await page.clock.install();
	const calls = await stubApi(page, (req) =>
		key(req) === 'POST /api/auth/otp/request' ? { status: 204 } : undefined
	);
	await page.goto('/login');
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByRole('button', { name: 'Gửi mã đăng nhập' }).click();

	await expect(page.getByText(/chỉ được gửi tới/)).toContainText('nếu email này đã có tài khoản');
	const resend = page.getByRole('button', { name: /Gửi lại mã/ });
	await expect(resend).toBeDisabled();
	await expect(resend).toHaveText('Gửi lại mã (30s)');

	await page.clock.runFor(30_000);
	await expect(resend).toBeEnabled();
	await resend.click();
	await expect(page.getByRole('status')).toHaveText('Đã gửi lại. Mã mới thay cho mã cũ.');
	await expect(resend).toBeDisabled();
	await expect(page.getByLabel('Mã đăng nhập')).toBeVisible(); // stayed on the code step

	const sends = calls.filter((c) => c.path === '/api/auth/otp/request');
	expect(sends).toHaveLength(2);
	expect(sends[1].body).toEqual({ email: 'm@example.com' });
});

test('relay outage (503 email_unavailable) explains and gives the wait', async ({ page }) => {
	await page.route('**/api/auth/otp/request', (r) =>
		r.fulfill({
			status: 503,
			headers: { 'Retry-After': '120' },
			contentType: 'application/problem+json',
			body: JSON.stringify({
				type: 'about:blank',
				title: 'x',
				status: 503,
				code: 'email_unavailable'
			})
		})
	);
	await page.goto('/login');
	await page.getByLabel('Email').fill('m@example.com');
	await page.getByRole('button', { name: 'Gửi mã đăng nhập' }).click();
	await expect(page.getByRole('alert')).toHaveText(
		'Hệ thống email đang gặp sự cố. Thử lại sau 2 phút.'
	);
	await expect(page.getByLabel('Email')).toBeVisible(); // no code step: nothing was sent
});
