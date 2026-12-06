import { expect, test, type Page } from '@playwright/test';
import { csrfRejected, me } from '../../lib/testing/e2e-stub';

test.use({ viewport: { width: 360, height: 780 } });

type Rsvp = {
	user: { id: string; display_name: string; active: boolean };
	guests: number;
	units: number;
	status: 'going' | 'waitlist';
	joined_at: string;
	left_at: null;
};
type Ev = Record<string, unknown> & {
	id: string;
	capacity: number | null;
	roster: Rsvp[];
	host: { id: string; display_name: string; active: boolean };
	cancelled_at: string | null;
};

const USERS: Record<string, string> = { u1: 'Minh', u2: 'Huy' };

/**
 * In-memory events API for the UI flow. Promotion is a simplified first-fit in join order; the real
 * rule (and its property tests) live in the backend. Switch `as.id` to act as another member.
 */
async function fakeEvents(page: Page) {
	const as = { id: 'u1' };
	const events = new Map<string, Ev>();
	const sent: { method: string; path: string; body: unknown }[] = [];
	let seq = 0;

	const going = (e: Ev) =>
		e.roster.filter((r) => r.status === 'going').reduce((n, r) => n + r.units, 0);
	const fits = (e: Ev, units: number) => e.capacity === null || going(e) + units <= e.capacity;
	const promote = (e: Ev) => {
		for (const r of e.roster) if (r.status === 'waitlist' && fits(e, r.units)) r.status = 'going';
	};
	const view = (e: Ev) => {
		const mine = e.roster.find((r) => r.user.id === as.id) ?? null;
		return {
			...e,
			going_units: going(e),
			waitlist_count: e.roster.filter((r) => r.status === 'waitlist').length,
			my_rsvp: mine,
			roster: e.roster
		};
	};
	const problem = (status: number, code: string) => ({
		status,
		contentType: 'application/problem+json',
		body: JSON.stringify({ type: 'about:blank', title: code, status, code })
	});

	await page.route('**/api/**', async (route) => {
		const req = route.request();
		const path = new URL(req.url()).pathname;
		const body = req.postData() ? (req.postDataJSON() as Record<string, unknown>) : null;
		sent.push({ method: req.method(), path, body });
		if (csrfRejected(req)) return route.fulfill(problem(415, 'unsupported_media_type'));
		const m = path.match(/^\/api\/events\/([^/]+)(\/[a-z]+)?$/);
		const e = m ? events.get(m[1]) : undefined;
		const k = `${req.method()} ${m ? '/api/events/:id' + (m[2] ?? '') : path}`;
		switch (k) {
			case 'GET /api/me':
				return route.fulfill({ json: me({ id: as.id, display_name: USERS[as.id] }) });
			case 'GET /api/events':
				return route.fulfill({
					json: { items: [...events.values()].map(view), next_cursor: null }
				});
			case 'POST /api/events': {
				const id = `e${++seq}`;
				const ev: Ev = {
					id,
					host: { id: as.id, display_name: USERS[as.id], active: true },
					title: body?.title,
					activity: body?.activity,
					starts_at: new Date(String(body?.starts_at)).toISOString(),
					location: body?.location,
					capacity: (body?.capacity as number | null) ?? null,
					notes: body?.notes ?? '',
					cancelled_at: null,
					created_at: '2026-12-06T00:00:00Z',
					updated_at: '2026-12-06T00:00:00Z',
					roster: []
				};
				events.set(id, ev);
				return route.fulfill({ status: 201, json: view(ev) });
			}
		}
		if (!e) return route.fulfill(problem(404, 'not_found'));
		switch (k) {
			case 'GET /api/events/:id':
				return route.fulfill({ json: view(e) });
			case 'PUT /api/events/:id/rsvp': {
				const guests = Number(body?.guests);
				const r = e.roster.find((x) => x.user.id === as.id);
				if (!r) {
					const status = fits(e, 1 + guests) ? 'going' : 'waitlist';
					e.roster.push({
						user: { id: as.id, display_name: USERS[as.id], active: true },
						guests,
						units: 1 + guests,
						status,
						joined_at: new Date().toISOString(),
						left_at: null
					});
				} else {
					if (r.status === 'going' && guests > r.guests && !fits(e, guests - r.guests))
						return route.fulfill(problem(409, 'guests_exceed_capacity'));
					r.guests = guests;
					r.units = 1 + guests;
					promote(e);
				}
				return route.fulfill({ json: view(e) });
			}
			case 'DELETE /api/events/:id/rsvp': {
				const left = e.roster.find((x) => x.user.id === as.id);
				e.roster = e.roster.filter((x) => x.user.id !== as.id);
				promote(e);
				// Like the backend today: the left row comes back as my_rsvp (contract says null).
				const v = view(e);
				return route.fulfill({
					json: {
						...v,
						my_rsvp: left ? { ...left, status: 'left', left_at: '2026-12-06T02:00:00Z' } : null
					}
				});
			}
			case 'POST /api/events/:id/cancel':
				if (e.host.id !== as.id) return route.fulfill(problem(403, 'forbidden'));
				e.cancelled_at = '2026-12-06T01:00:00Z';
				return route.fulfill({ json: view(e) });
		}
		return route.fulfill(problem(501, 'not_implemented'));
	});
	return { as, sent };
}

test('create (with weekly repeat) -> join -> waitlist -> promote', async ({ page }) => {
	const api = await fakeEvents(page);

	await page.goto('/');
	await page.getByRole('link', { name: 'Sự kiện' }).click();
	await expect(page).toHaveURL(/\/events\/new$/);
	await page.getByLabel('Tên').fill('Cầu lông tối T7');
	await page.getByLabel('Ngày').fill('2026-12-12');
	await page.getByLabel('Giờ').fill('19:30');
	await page.getByLabel('Địa điểm').fill('Sân Tao Đàn');
	await page.getByLabel(/Số chỗ/).fill('2');
	await page.getByText('4 tuần').click();
	await expect(page.getByText('Tạo thêm 4 buổi')).toBeVisible();
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();

	await expect(page).toHaveURL(/\/events\/e1$/);
	expect(api.sent.find((c) => c.method === 'POST')?.body).toEqual({
		title: 'Cầu lông tối T7',
		activity: 'Cầu lông',
		starts_at: '2026-12-12T19:30:00+07:00',
		location: 'Sân Tao Đàn',
		capacity: 2,
		notes: '',
		repeat_weeks: 4
	});
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Cầu lông tối T7');
	await expect(page.locator('.when')).toContainText('Thứ Bảy, 12/12 · 19:30');

	// Host joins with a guest: full (2/2).
	await page.getByRole('button', { name: 'Tham gia' }).click();
	await expect(page.getByText('Bạn đã tham gia')).toBeVisible();
	await page.getByRole('button', { name: 'Thêm một khách' }).click();
	await expect(page.locator('output')).toHaveText('1');
	await expect(page.getByText('còn 0 chỗ')).toBeVisible();
	await page.getByRole('button', { name: 'Thêm một khách' }).click(); // 409: no room
	await expect(page.getByRole('alert')).toHaveText('Không đủ chỗ cho thêm khách.');

	// Huy arrives: full, so he goes to the waitlist.
	api.as.id = 'u2';
	await page.reload();
	await expect(page.getByRole('button', { name: 'Sửa' })).toHaveCount(0); // not host
	await page.getByRole('button', { name: 'Vào danh sách chờ' }).click();
	await expect(page.getByText('Bạn đang chờ chỗ · thứ 1')).toBeVisible();

	// Minh drops the guest: Huy is promoted.
	api.as.id = 'u1';
	await page.reload();
	await page.getByRole('button', { name: 'Bớt một khách' }).click();
	await expect(page.locator('ol').first()).toContainText('Huy');
	api.as.id = 'u2';
	await page.reload();
	await expect(page.getByText('Bạn đã tham gia')).toBeVisible();

	// Leave is one tap, no confirm.
	await page.getByRole('button', { name: 'Rời' }).click();
	await expect(page.getByRole('button', { name: 'Tham gia' })).toBeVisible();
});

test('host cancels after confirming; event stays visible, marked', async ({ page }) => {
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Đá bóng');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await page.getByRole('button', { name: 'Huỷ sự kiện…' }).click();
	await page.getByRole('button', { name: 'Huỷ sự kiện', exact: true }).click();
	await expect(page.locator('.banner')).toHaveText('Đã huỷ');
	await expect(page.getByText('Sự kiện đã bị huỷ.')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Sửa' })).toHaveCount(0);
	expect(api.sent.some((c) => c.path === '/api/events/e1/cancel')).toBe(true);
});

test('share copies the roster text when there is no share sheet', async ({ page, context }) => {
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	await page.addInitScript(() => {
		// Force the clipboard path: desktop Chromium may expose navigator.share.
		Object.defineProperty(navigator, 'share', { value: undefined });
	});
	await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Cầu lông');
	await page.getByLabel('Ngày').fill('2026-12-12');
	await page.getByLabel('Địa điểm').fill('Sân B');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await page.getByRole('button', { name: 'Tham gia' }).click();
	await page.getByRole('button', { name: 'Chia sẻ' }).click();
	await expect(page.getByText('Đã sao chép, dán vào nhóm chat.')).toBeVisible();
	const text = await page.evaluate(() => navigator.clipboard.readText());
	expect(text).toContain('Thứ Bảy, 12/12 lúc 19:00');
	expect(text).toContain('1. Minh');
	expect(text).toMatch(/Tham gia: http:\/\/localhost:\d+\/events\/e1$/);
});
