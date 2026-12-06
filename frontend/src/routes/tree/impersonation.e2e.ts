import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

const root = me({ id: 'u1', display_name: 'Bang', is_root: true, has_password: true });
const huy = me({ id: 'u3', display_name: 'Huy', email: 'h@example.com' });
const node = (id: string, name: string, depth: number, over: Record<string, unknown> = {}) => ({
	id,
	display_name: name,
	email: null,
	parent_id: depth === 0 ? null : 'u1',
	invited_by: null,
	depth,
	can_invite: true,
	revoked_at: null,
	active: true,
	can_manage: depth > 0,
	created_at: '2026-12-01T00:00:00Z',
	...over
});
const tree = [node('u1', 'Bang', 0), node('u3', 'Huy', 1)];

test('manager acts as a member: 2 taps in, banner everywhere, 1 tap out', async ({ page }) => {
	let as: 'actor' | 'target' = 'actor';
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return {
					json:
						as === 'actor'
							? root
							: { ...huy, impersonated_by: { id: 'u1', display_name: 'Bang', active: true } }
				};
			case 'GET /api/tree':
				return { json: tree };
			case 'GET /api/balances':
				return { json: { owe: [], owed: [] } };
			case 'GET /api/events':
				return { json: { items: [], next_cursor: null } };
			case 'GET /api/me/impersonations':
				return { json: [] };
			case 'POST /api/users/u3/impersonate':
				as = 'target';
				return {
					json: { ...huy, impersonated_by: { id: 'u1', display_name: 'Bang', active: true } }
				};
			case 'POST /api/auth/impersonation/end':
				as = 'actor';
				return { json: root };
		}
		return undefined;
	});

	await page.goto('/tree');
	await expect(page.getByRole('status')).toHaveCount(0);
	await page.getByRole('button', { name: /^Huy/ }).click();
	await page.getByRole('button', { name: 'Xem với tư cách Huy' }).click();

	await expect(page).toHaveURL(/\/$/);
	const banner = page.getByRole('status').filter({ hasText: 'Đang xem với tư cách' });
	await expect(banner).toContainText('Đang xem với tư cách Huy');

	// Me as the target: no password change, no logout (both 403 while impersonating).
	await page.goto('/me');
	await expect(banner).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Mật khẩu' })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Đăng xuất' })).toHaveCount(0);

	await banner.getByRole('button', { name: 'Thoát' }).click();
	await expect(page).toHaveURL(/\/tree$/);
	await expect(banner).toHaveCount(0);
	expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual([
		'/api/users/u3/impersonate',
		'/api/auth/impersonation/end'
	]);
});

test('a lapsed impersonation returns to the manager on the same page', async ({ page }) => {
	let lapsed = true;
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return lapsed
					? {
							status: 401,
							json: {
								type: 'about:blank',
								title: 'Unauthorized',
								status: 401,
								code: 'unauthenticated'
							}
						}
					: { json: root };
			case 'GET /api/tree':
				return { json: tree };
			case 'POST /api/auth/impersonation/end':
				lapsed = false;
				return { json: root };
		}
		return undefined;
	});
	await page.goto('/tree');
	await expect(page).toHaveURL(/\/tree$/);
	await expect(page.getByText('(bạn)')).toBeVisible();
	await expect(page.getByRole('status')).toHaveCount(0);
	expect(calls.map((c) => `${c.method} ${c.path}`)).toContain('POST /api/auth/impersonation/end');
	expect(calls.some((c) => c.path.startsWith('/login'))).toBe(false);
});

test('Me lists who acted as you', async ({ page }) => {
	await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: huy };
			case 'GET /api/me/impersonations':
				return {
					json: [
						{
							actor: { id: 'u1', display_name: 'Bang', active: true },
							started_at: '2026-12-05T12:00:00Z',
							expires_at: '2026-12-05T13:00:00Z',
							ended_at: '2026-12-05T12:20:00Z'
						}
					]
				};
		}
		return undefined;
	});
	await page.goto('/me');
	const card = page.getByRole('region', { name: 'Ai đã xem với tư cách bạn' });
	await expect(card).toContainText('Bang');
	await expect(card).toContainText('05/12 19:00 – 05/12 19:20');
});
