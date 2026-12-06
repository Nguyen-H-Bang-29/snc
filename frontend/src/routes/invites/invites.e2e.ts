import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

const invite = (id: string, over = {}) => ({
	id,
	status: 'pending',
	placement: 'child',
	created_at: '2026-12-06T00:00:00Z',
	expires_at: '2026-12-13T00:00:00Z',
	redeemed_by: null,
	redeemed_at: null,
	...over
});

test('create a peer invite; the list refreshes and shows it', async ({ page }) => {
	let list = [
		invite('i0', {
			status: 'redeemed',
			redeemed_by: { id: 'u9', display_name: 'Tú', active: true },
			redeemed_at: '2026-12-05T12:00:00Z'
		})
	];
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'GET /api/invites':
				return { json: list };
			case 'POST /api/invites':
				list = [invite('i1', { placement: 'peer' }), ...list];
				return {
					status: 201,
					json: { token: 'tok', url: 'http://localhost/i/tok', invite: list[0] }
				};
		}
	});

	await page.goto('/invites');
	await expect(page.getByText('Tú')).toBeVisible(); // A5: whom I invited
	await page.getByLabel('Ngang hàng với bạn').check();
	await page.getByRole('button', { name: 'Tạo link mời' }).click();
	await expect(page.getByLabel('Link chia sẻ')).toHaveValue('http://localhost/i/tok');
	await expect(page.getByText('Đang chờ')).toBeVisible();
	expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ placement: 'peer' });
});

test('revoke a pending invite', async ({ page }) => {
	let list = [invite('i1')];
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'GET /api/invites':
				return { json: list };
			case 'DELETE /api/invites/i1':
				list = [invite('i1', { status: 'revoked' })];
				return { status: 204 };
		}
	});
	await page.goto('/invites');
	await page.getByRole('button', { name: 'Huỷ' }).click();
	await expect(page.getByText('Đã huỷ')).toBeVisible();
	expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/invites/i1')).toBe(true);
});

test('root has no placement choice; members without can_invite see why; list degrades', async ({
	page
}) => {
	let current = me({ is_root: true });
	await stubApi(page, (req) => (key(req) === 'GET /api/me' ? { json: current } : undefined));
	await page.goto('/invites');
	await expect(page.getByLabel('Ngang hàng với bạn')).toHaveCount(0);
	await expect(page.getByText('Chưa tải được danh sách lời mời.')).toBeVisible();

	current = me({ can_invite: false });
	await page.reload();
	await expect(page.getByText(/chưa được quyền mời/)).toBeVisible();
});
