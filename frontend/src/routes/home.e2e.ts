import { expect, test, type Page } from '@playwright/test';

/** Stubs the API at the network layer: e2e checks the UI flow, not the backend. */
async function stubApi(page: Page, authed = true): Promise<void> {
	const now = Date.now();
	const day = 24 * 3600 * 1000;
	const ev = (id: string, offsetDays: number, extra: object = {}) => ({
		id,
		host: { id: 'u1', display_name: 'Lan', active: true },
		title: `Cầu lông ${id}`,
		activity: 'Cầu lông',
		starts_at: new Date(now + offsetDays * day).toISOString(),
		location: 'Sân Tao Đàn',
		capacity: 12,
		going_units: 6,
		waitlist_count: 0,
		cancelled_at: null,
		my_rsvp: null,
		...extra
	});
	await page.route('**/api/**', async (route) => {
		const url = new URL(route.request().url());
		const path = url.pathname;
		if (!authed) {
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
		const bodies: Record<string, unknown> = {
			'/api/me': {
				id: 'u2',
				display_name: 'Minh',
				email: 'm@example.com',
				email_verified: true,
				has_password: true,
				is_root: false,
				can_invite: true,
				bank: null,
				pay_qr_url: null,
				created_at: new Date(now).toISOString()
			},
			'/api/balances': {
				owe_vnd: 85000,
				owed_vnd: 0,
				owe: [
					{
						bill_id: 'b1',
						bill_no: 7,
						title: 'Tiền sân T7',
						counterparty: { id: 'u1', display_name: 'Lan', active: true },
						amount_vnd: 85000,
						created_at: new Date(now).toISOString()
					}
				],
				owed: []
			},
			'/api/events': {
				// C: a server older than openapi 0.19 still lists cancelled events; home drops them.
				items: [
					ev('A', 0.01),
					ev('B', 3),
					ev('C', 3, { cancelled_at: new Date(now).toISOString() })
				],
				next_cursor: null
			}
		};
		if (path === '/api/events' && url.searchParams.get('scope') === 'past') {
			const past = ['P1', 'P2', 'P3', 'P4'].map((id, i) => ev(id, -(i + 1) / 24));
			past.unshift(ev('PX', -0.5 / 24, { cancelled_at: new Date(now).toISOString() }));
			return route.fulfill({ json: { items: [...past, ev('Old', -2)], next_cursor: null } });
		}
		return route.fulfill({ json: bodies[path] ?? {} });
	});
}

test.use({ viewport: { width: 360, height: 780 } });

test('home shows debts with a pay action, the calendar and upcoming events', async ({ page }) => {
	await stubApi(page);
	await page.goto('/');
	await expect(page.getByText('Chào,')).toContainText('Minh');
	await expect(page.getByRole('heading', { name: 'Bạn đang nợ' })).toBeVisible();
	await expect(page.getByRole('link', { name: 'Trả' })).toHaveAttribute('href', '/bills/b1');
	await expect(page.getByText('Cầu lông A')).toBeVisible();
});

test('cancelled events appear nowhere on home (SPEC v0.19 B9)', async ({ page }) => {
	await stubApi(page);
	await page.goto('/');
	await expect(page.getByText('Cầu lông B')).toBeVisible();
	await expect(page.getByText('Cầu lông C')).toHaveCount(0);
	await expect(page.getByText('Cầu lông PX')).toHaveCount(0);
	await expect(page.getByText('Đã huỷ')).toHaveCount(0);
	// Upcoming lists A and B only.
	await expect(page.getByRole('region', { name: 'Sắp diễn ra' }).getByRole('link')).toHaveCount(2);
});

test('"Vừa diễn ra" lists the last few events of the past day', async ({ page }) => {
	await stubApi(page);
	await page.goto('/');
	const recent = page.getByRole('region', { name: 'Vừa diễn ra' });
	await expect(recent.getByRole('link')).toHaveCount(3);
	await expect(recent.getByRole('link').first()).toHaveAttribute('href', '/events/P1');
	await expect(recent.getByText('Cầu lông Old')).toHaveCount(0);
});

test('tapping a marked day filters the list; tapping again clears it', async ({ page }) => {
	await stubApi(page);
	await page.goto('/');
	const marked = page.getByRole('gridcell', { name: /có sự kiện/ });
	await marked.first().click();
	await expect(page.getByText('Cầu lông A')).toBeVisible();
	await expect(page.getByText('Cầu lông B')).toHaveCount(0);
	await page.getByRole('button', { name: 'Xem tất cả' }).click();
	await expect(page.getByText('Cầu lông B')).toBeVisible();
});

test('unauthenticated visitors are sent to login', async ({ page }) => {
	await stubApi(page, false);
	await page.goto('/');
	await expect(page).toHaveURL(/\/login$/);
});
