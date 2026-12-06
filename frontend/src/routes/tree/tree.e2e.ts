import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

const node = (id: string, name: string, parent: string | null, depth: number, over = {}) => ({
	id,
	display_name: name,
	email: null,
	parent_id: parent,
	invited_by: parent ? { id: parent, display_name: 'x', active: true } : null,
	depth,
	can_invite: true,
	can_manage: false,
	revoked_at: null,
	active: true,
	created_at: '2026-12-01T00:00:00Z',
	...over
});

test('manager cuts a branch after confirming, then sees it cut', async ({ page }) => {
	let cut = false;
	const tree = () => [
		node('u1', 'Root', null, 0),
		node('u2', 'Minh', 'u1', 1),
		node('u3', 'Huy', 'u2', 2, {
			can_manage: true,
			revoked_at: cut ? '2026-12-06T00:00:00Z' : null,
			active: !cut
		}),
		node('u4', 'Lan', 'u3', 3, { can_manage: true, active: !cut })
	];
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'GET /api/tree':
				return { json: tree() };
			case 'POST /api/users/u3/cut':
				cut = true;
				return { status: 204 };
		}
	});

	await page.goto('/tree');
	await expect(page.getByRole('button', { name: /Root/ })).toBeDisabled(); // not managed
	await page.getByRole('button', { name: /^Huy/ }).click();
	await page.getByRole('button', { name: 'Cắt nhánh' }).click();
	await expect(page.getByText('Cắt Huy và 1 người bên dưới?')).toBeVisible();
	await page.getByRole('button', { name: 'Xác nhận cắt' }).click();

	await expect(page.getByText('Đã cắt')).toBeVisible();
	await expect(page.getByRole('button', { name: /Khôi phục cả nhánh \(2 người\)/ })).toBeVisible();
	expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual([
		'/api/users/u3/cut'
	]);
});

test('manager toggles can_invite and creates a reset link', async ({ page }) => {
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'GET /api/tree':
				return {
					json: [node('u2', 'Minh', null, 0), node('u3', 'Huy', 'u2', 1, { can_manage: true })]
				};
			case 'PATCH /api/users/u3':
				return { json: node('u3', 'Huy', 'u2', 1, { can_manage: true, can_invite: false }) };
			case 'POST /api/users/u3/password-reset':
				return {
					status: 201,
					json: { url: 'http://localhost/r/tok123', expires_at: '2026-12-07T00:00:00Z' }
				};
		}
	});

	await page.goto('/tree');
	await page.getByRole('button', { name: /^Huy/ }).click();
	await page.getByLabel('Được mời thành viên mới').uncheck();
	await expect
		.poll(() => calls.find((c) => c.method === 'PATCH')?.body)
		.toEqual({ can_invite: false });

	await page.getByRole('button', { name: 'Tạo link đặt lại mật khẩu' }).click();
	await expect(page.getByLabel('Link chia sẻ')).toHaveValue('http://localhost/r/tok123');
	await expect(page.getByText(/Chỉ gửi link này cho chính Huy/)).toBeVisible();
});

test('signed-out visitors go to login and come back after', async ({ page }) => {
	await stubApi(page, () => ({
		status: 401,
		json: { type: 'about:blank', title: 'x', status: 401, code: 'unauthenticated' }
	}));
	await page.goto('/tree');
	await expect(page).toHaveURL(/\/login\?next=%2Ftree$/);
});
