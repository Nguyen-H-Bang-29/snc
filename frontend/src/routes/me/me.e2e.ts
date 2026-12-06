import { expect, test } from '@playwright/test';
import { key, me, stubApi } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

test('member creates a peer invite and gets a shareable link', async ({ page }) => {
	const calls = await stubApi(page, (req) => {
		switch (key(req)) {
			case 'GET /api/me':
				return { json: me() };
			case 'POST /api/invites':
				return {
					status: 201,
					json: {
						token: 'tok',
						url: 'http://localhost/i/tok',
						invite: {
							id: 'i1',
							status: 'pending',
							placement: 'peer',
							created_at: '2026-12-06T00:00:00Z',
							expires_at: '2026-12-13T00:00:00Z',
							redeemed_by: null,
							redeemed_at: null
						}
					}
				};
		}
	});

	await page.goto('/me');
	await page.getByLabel('Ngang hàng với bạn').check();
	await page.getByRole('button', { name: 'Tạo link mời' }).click();
	await expect(page.getByLabel('Link')).toHaveValue('http://localhost/i/tok');
	await expect(page.getByText(/ngang hàng với bạn/)).toBeVisible();
	expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ placement: 'peer' });
});

test('root sees no placement choice; members without can_invite see why', async ({ page }) => {
	let current = me({ is_root: true });
	await stubApi(page, (req) => (key(req) === 'GET /api/me' ? { json: current } : undefined));
	await page.goto('/me');
	await expect(page.getByText('Người đứng đầu')).toBeVisible();
	await expect(page.getByLabel('Ngang hàng với bạn')).toHaveCount(0);

	current = me({ can_invite: false });
	await page.reload();
	await expect(page.getByText(/chưa được quyền mời/)).toBeVisible();
});
