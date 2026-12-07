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
	series_id: string | null;
};

const USERS: Record<string, string> = { u1: 'Minh', u2: 'Huy' };

/**
 * In-memory events API for the UI flow. Promotion is a simplified first-fit in join order; the real
 * rule (and its property tests) live in the backend. Switch `as.id` to act as another member.
 */
async function fakeEvents(page: Page) {
	const as = { id: 'u1' };
	const events = new Map<string, Ev>();
	const sent: { method: string; path: string; search: string; body: unknown }[] = [];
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
		const { pathname: path, search } = new URL(req.url());
		const body = req.postData() ? (req.postDataJSON() as Record<string, unknown>) : null;
		sent.push({ method: req.method(), path, search, body });
		if (csrfRejected(req)) return route.fulfill(problem(415, 'unsupported_media_type'));
		const m = path.match(/^\/api\/events\/([^/]+)(\/[a-z]+)?$/);
		const e = m ? events.get(m[1]) : undefined;
		const k = `${req.method()} ${m ? '/api/events/:id' + (m[2] ?? '') : path}`;
		switch (k) {
			case 'GET /api/me':
				return route.fulfill({ json: me({ id: as.id, display_name: USERS[as.id] }) });
			case 'GET /api/events': {
				// openapi 0.19: listEvents leaves cancelled events out; getEvent still returns them.
				const listed = [...events.values()].filter((x) => x.cancelled_at === null);
				return route.fulfill({ json: { items: listed.map(view), next_cursor: null } });
			}
			case 'POST /api/events': {
				const id = `e${++seq}`;
				const ev: Ev = {
					id,
					host: { id: as.id, display_name: USERS[as.id], active: true },
					title: body?.title,
					activity: body?.activity,
					starts_at: new Date(String(body?.starts_at)).toISOString(),
					ends_at: typeof body?.ends_at === 'string' ? new Date(body.ends_at).toISOString() : null,
					location: body?.location,
					capacity: (body?.capacity as number | null) ?? null,
					notes: body?.notes ?? '',
					cancelled_at: null,
					series_id: Number(body?.repeat_weeks ?? 0) > 0 ? `s${seq}` : null,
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
			case 'POST /api/events/:id/repeat': {
				// SPEC v0.15: n copies after the series' latest open occurrence (here: the source).
				const weeks = Number(body?.weeks ?? 1);
				e.series_id ??= `s${e.id}`;
				let first: Ev | undefined;
				for (let k = 1; k <= weeks; k++) {
					const id = `e${++seq}`;
					const at = new Date(Date.parse(String(e.starts_at)) + k * 7 * 86_400_000).toISOString();
					const copy: Ev = { ...e, id, starts_at: at, roster: [], cancelled_at: null };
					copy.host = { id: as.id, display_name: USERS[as.id], active: true };
					events.set(id, copy);
					first ??= copy;
				}
				return route.fulfill({ status: 201, json: view(first as Ev) });
			}
			case 'PATCH /api/events/:id':
				if (e.host.id !== as.id) return route.fulfill(problem(403, 'forbidden'));
				Object.assign(e, body);
				return route.fulfill({ json: view(e) });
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
	await expect(page.locator('.activity')).toHaveText('Cầu lông · Hằng tuần');
	await expect(page.getByRole('button', { name: 'Sửa sự kiện' })).toBeVisible(); // host, series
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
	// Wait for Huy's page first: right after a reload nothing is rendered, and any count is 0.
	await expect(page.getByRole('button', { name: 'Vào danh sách chờ' })).toBeVisible();
	// Not host. By role and exact name: the closed scope sheet is labelled "Sửa sự kiện lặp lại".
	await expect(page.getByRole('button', { name: 'Sửa sự kiện', exact: true })).toHaveCount(0);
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
	await expect(page.getByRole('link', { name: 'Sửa sự kiện' })).toHaveCount(0);
	expect(api.sent.some((c) => c.path === '/api/events/e1/cancel')).toBe(true);
});

test('a cancelled event is gone from home when the host goes back (SPEC v0.19 B9)', async ({
	page
}) => {
	await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Đá bóng');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await page.getByRole('link', { name: 'Quay lại' }).click();
	const upcoming = page.getByRole('region', { name: 'Sắp diễn ra' });
	await upcoming.getByRole('link', { name: /Đá bóng/ }).click();
	await page.getByRole('button', { name: 'Huỷ sự kiện…' }).click();
	await page.getByRole('button', { name: 'Huỷ sự kiện', exact: true }).click();
	await expect(page.locator('.banner')).toHaveText('Đã huỷ');
	await page.goBack();
	await expect(page).toHaveURL(/\/$/);
	await expect(upcoming.getByText('Chưa có sự kiện nào.')).toBeVisible();
	await expect(page.getByText('Đá bóng')).toHaveCount(0);
});

test('"Tạo hoá đơn" shows for the host and for anyone going, not for the waitlist (SPEC v0.21 B10)', async ({
	page
}) => {
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Cầu lông');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByLabel(/Số chỗ/).fill('2');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	const bill = page.getByRole('link', { name: 'Tạo hoá đơn' });
	await expect(bill).toHaveAttribute('href', '/bills/new?event=e1'); // host, not joined

	// Huy, not the host: nothing until he is going.
	api.as.id = 'u2';
	await page.reload();
	await expect(page.getByRole('button', { name: 'Tham gia' })).toBeVisible();
	await expect(bill).toHaveCount(0);
	await page.getByRole('button', { name: 'Tham gia' }).click();
	await expect(page.getByText('Bạn đã tham gia')).toBeVisible();
	await expect(bill).toHaveAttribute('href', '/bills/new?event=e1');
	// Edit and cancel stay host-only.
	await expect(page.getByRole('link', { name: 'Sửa sự kiện' })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Huỷ sự kiện…' })).toHaveCount(0);

	// On the waitlist he did not play: no bill.
	await page.getByRole('button', { name: 'Rời' }).click();
	api.as.id = 'u1';
	await page.reload();
	await page.getByRole('button', { name: 'Tham gia' }).click();
	await page.getByRole('button', { name: 'Thêm một khách' }).click();
	await expect(page.getByText('còn 0 chỗ')).toBeVisible();
	api.as.id = 'u2';
	await page.reload();
	await page.getByRole('button', { name: 'Vào danh sách chờ' }).click();
	await expect(page.getByText(/Bạn đang chờ chỗ/)).toBeVisible();
	await expect(bill).toHaveCount(0);
});

test('end time: optional on the form, shown as a range, cleared on edit (SPEC v0.22)', async ({
	page,
	context
}) => {
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	await page.addInitScript(() => {
		Object.defineProperty(navigator, 'share', { value: undefined });
	});
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Cầu lông');
	await page.getByLabel('Ngày').fill('2026-12-12');
	await page.getByLabel('Giờ', { exact: true }).fill('22:00');
	const end = page.getByLabel('Kết thúc (nếu có)');
	await expect(end).toHaveValue('');
	await end.fill('00:30');
	await expect(page.getByText('Kết thúc vào hôm sau.')).toBeVisible();
	await end.fill('23:30');
	await expect(page.getByText('Kết thúc vào hôm sau.')).toHaveCount(0);
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await expect(page).toHaveURL(/\/events\/e1$/);
	expect(api.sent.find((c) => c.method === 'POST')?.body).toMatchObject({
		starts_at: '2026-12-12T22:00:00+07:00',
		ends_at: '2026-12-12T23:30:00+07:00'
	});
	await expect(page.locator('.when')).toContainText('Thứ Bảy, 12/12 · 22:00–23:30');
	await page.getByRole('button', { name: 'Chia sẻ' }).click();
	await expect(page.getByText('Đã sao chép, dán vào nhóm chat.')).toBeVisible();
	expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(
		'Thứ Bảy, 12/12 lúc 22:00–23:30'
	);

	// Home card shows the range too.
	await page.getByRole('link', { name: 'Quay lại' }).click();
	await expect(page.getByRole('link', { name: /Cầu lông/ }).locator('time')).toHaveText(
		'22:00–23:30'
	);

	// Edit: the end is prefilled; clearing it sends ends_at: null and nothing else.
	await page.goto('/events/e1/edit');
	await expect(page.getByLabel('Kết thúc (nếu có)')).toHaveValue('23:30');
	await page.getByRole('button', { name: 'Bỏ giờ kết thúc' }).click();
	await expect(page.getByLabel('Kết thúc (nếu có)')).toHaveValue('');
	await page.getByRole('button', { name: 'Lưu' }).click();
	await expect(page).toHaveURL(/\/events\/e1$/);
	expect(api.sent.find((c) => c.method === 'PATCH')?.body).toEqual({ ends_at: null });
	await expect(page.locator('.when')).toContainText('Thứ Bảy, 12/12 · 22:00');
	await expect(page.locator('.when')).not.toContainText('–');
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

test('series: edit and cancel ask "this" or "this and following"', async ({ page }) => {
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Cầu lông T7');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByText('8 tuần').click();
	await expect(page.getByText('bạn chọn chỉ một buổi hay cả các buổi sau')).toBeVisible();
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();

	// Edit: the sheet defaults to "this" (focused), and "following" carries through to the PATCH.
	await page.getByRole('button', { name: 'Sửa sự kiện' }).click();
	const sheet = page.getByRole('dialog', { name: 'Sửa sự kiện lặp lại' });
	await expect(sheet.getByRole('button', { name: 'Chỉ buổi này' })).toBeFocused();
	await sheet.getByRole('button', { name: 'Buổi này và các buổi sau' }).click();
	await expect(page).toHaveURL(/\/events\/e1\/edit\?scope=following$/);
	await expect(page.getByRole('note')).toContainText('các buổi sau');
	await page.getByLabel('Địa điểm').fill('Sân B');
	await page.getByRole('button', { name: 'Lưu' }).click();
	await expect(page).toHaveURL(/\/events\/e1$/);
	const patch = api.sent.find((c) => c.method === 'PATCH');
	expect(patch?.search).toBe('?scope=following');
	expect(patch?.body).toEqual({ location: 'Sân B' });

	// Esc closes the sheet without navigating.
	await page.getByRole('button', { name: 'Sửa sự kiện' }).click();
	await page.keyboard.press('Escape');
	await expect(sheet).toBeHidden();
	await expect(page).toHaveURL(/\/events\/e1$/);

	// Cancel: the confirm offers both scopes.
	await page.getByRole('button', { name: 'Huỷ sự kiện…' }).click();
	await page.getByRole('button', { name: 'Buổi này và các buổi sau' }).click();
	await expect(page.locator('.banner')).toHaveText('Đã huỷ');
	expect(api.sent.find((c) => c.path === '/api/events/e1/cancel')?.search).toBe('?scope=following');
});

test('one-off events skip the scope question', async ({ page }) => {
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Đá bóng');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await expect(page.locator('.activity')).toHaveText('Cầu lông');
	await page.getByRole('link', { name: 'Sửa sự kiện' }).click();
	await expect(page).toHaveURL(/\/events\/e1\/edit$/);
	await expect(page.getByRole('note')).toHaveCount(0);
	await page.getByLabel('Địa điểm').fill('Sân C');
	await page.getByRole('button', { name: 'Lưu' }).click();
	await expect(page).toHaveURL(/\/events\/e1$/);
	expect(api.sent.find((c) => c.method === 'PATCH')?.search).toBe('');
});

test('repeat: one sheet, 4 weeks by default, any of 1/4/8/12 in two taps', async ({ page }) => {
	const api = await fakeEvents(page);
	await page.goto('/events/new');
	await page.getByLabel('Tên').fill('Cầu lông');
	await page.getByLabel('Ngày').fill('2026-12-12');
	await page.getByLabel('Địa điểm').fill('Sân A');
	await page.getByRole('button', { name: 'Tạo sự kiện' }).click();
	await expect(page).toHaveURL(/\/events\/e1$/);

	await page.getByRole('button', { name: 'Lặp lại…' }).click();
	const sheet = page.getByRole('dialog', { name: 'Lặp lại hằng tuần' });
	await expect(sheet.getByRole('radio', { name: '4 tuần' })).toBeChecked();
	await expect(sheet.getByRole('button', { name: 'Thêm 4 tuần' })).toBeFocused();
	await expect(sheet).toContainText('Bắt đầu từ tuần sau'); // one-off: no series yet
	await sheet.getByRole('button', { name: 'Thêm 4 tuần' }).click();

	await expect(page).toHaveURL(/\/events\/e2$/);
	await expect(page.locator('.when')).toContainText('Thứ Bảy, 19/12');
	await expect(page.locator('.activity')).toHaveText('Cầu lông · Hằng tuần');
	const repeats = () => api.sent.filter((c) => c.path.endsWith('/repeat'));
	expect(repeats().map((c) => c.body)).toEqual([{ weeks: 4 }]);

	// Now in a series; picking another count changes the button.
	await page.getByRole('button', { name: 'Lặp lại…' }).click();
	await expect(sheet).toContainText('Thêm sau buổi cuối của chuỗi');
	await sheet.getByText('1 tuần').click();
	await sheet.getByRole('button', { name: 'Thêm 1 tuần' }).click();
	await expect(page).toHaveURL(/\/events\/e6$/);
	expect(repeats().map((c) => c.body)).toEqual([{ weeks: 4 }, { weeks: 1 }]);
});
