import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

const invite = (id: string, over = {}) => ({
	id,
	status: 'active',
	placement: 'child',
	created_at: '2026-12-06T00:00:00Z',
	expires_at: '2026-12-13T00:00:00Z',
	joined: [],
	...over
});
const joined = (id: string, display_name: string, joined_at: string) => ({
	user: { id, display_name, active: true },
	joined_at
});
const TWO = [
	joined('u8', 'Tú', '2026-12-05T12:00:00Z'),
	joined('u9', 'Hà', '2026-12-06T02:30:00Z')
];

test('create a peer invite; the list refreshes and shows it (A1, v0.23: reusable)', async ({
	page
}) => {
	let list = [invite('i0', { status: 'expired', joined: TWO })];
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
	// A5: everyone who joined with a link, not one name.
	const old = page.getByRole('listitem').filter({ hasText: 'Hết hạn' });
	await expect(old).toContainText('Tú');
	await expect(old).toContainText('Hà');
	await expect(old).toContainText('2 người đã tham gia');
	await expect(old.getByRole('button', { name: 'Huỷ link' })).toHaveCount(0); // nothing left to stop
	await expect(page.getByText(/dùng được cho nhiều người trong 7 ngày/)).toBeVisible();

	await page.getByLabel('Ngang hàng với bạn').check();
	await page.getByRole('button', { name: 'Tạo link mời' }).click();
	await expect(page.getByLabel('Link chia sẻ')).toHaveValue('http://localhost/i/tok');
	await expect(page.getByText(/Nhiều người dùng được link này/)).toBeVisible();
	const fresh = page.getByRole('listitem').filter({ hasText: 'Đang mở' });
	await expect(fresh).toContainText('Chưa ai tham gia');
	await expect(fresh).toContainText('Ngang hàng');
	expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ placement: 'peer' });
});

test('an active link that already has joins can still be revoked; its members stay listed', async ({
	page
}) => {
	let list = [invite('i1', { joined: TWO })];
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'GET /api/invites':
				return { json: list };
			case 'DELETE /api/invites/i1':
				list = [invite('i1', { status: 'revoked', joined: TWO })];
				return { status: 204 };
		}
	});
	await page.goto('/invites');
	await expect(page.getByText('Đang mở')).toBeVisible();
	await expect(page.getByText('Tú', { exact: true })).toBeVisible();
	await page.getByRole('button', { name: 'Huỷ link' }).click();
	await expect(page.getByText('Đã huỷ')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Huỷ link' })).toHaveCount(0);
	await expect(page.getByText('Tú', { exact: true })).toBeVisible();
	await expect(page.getByText('Hà', { exact: true })).toBeVisible();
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
