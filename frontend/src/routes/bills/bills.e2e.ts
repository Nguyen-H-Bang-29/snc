import { expect, test, type Page, type Route } from '@playwright/test';
import { csrfRejected, problem } from '../../lib/testing/e2e-stub';

const PEOPLE: Record<string, string> = { u1: 'An', u2: 'Minh', u3: 'Lan' };
const ref = (id: string) => ({ id, display_name: PEOPLE[id], active: true });
const BANKS = [
	{
		bin: '970436',
		code: 'VCB',
		short_name: 'Vietcombank',
		name: 'Ngân hàng TMCP Ngoại Thương Việt Nam'
	},
	{
		bin: '970407',
		code: 'TCB',
		short_name: 'Techcombank',
		name: 'Ngân hàng TMCP Kỹ thương Việt Nam'
	}
];
/** Stand-in for a media-origin URL (SPEC v0.16); the fake API has no /media. */
const PNG_URL =
	'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const PNG_1PX = Buffer.from(
	'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg==',
	'base64'
);

type Json = Record<string, unknown>;
interface Part {
	user_id: string;
	units?: number;
	amount_vnd?: number;
}
interface Share {
	debtor: ReturnType<typeof ref>;
	units: number;
	amount_vnd: number;
	status: 'paid' | 'unpaid';
	status_set_by: ReturnType<typeof ref> | null;
	status_set_at: string | null;
	is_creditor: boolean;
}

/** SPEC §4 Money, as the backend should do it: largest remainder at 1,000 ₫, residue to the creditor. */
function split(total: number, parts: Part[], mode: string, creditor: string) {
	if (mode === 'exact') {
		return { amounts: parts.map((p) => p.amount_vnd ?? 0), residue: 0 };
	}
	const units = parts.map((p) => p.units ?? 1);
	const sum = units.reduce((a, b) => a + b, 0);
	const exact = units.map((u) => (total * u) / sum);
	const amounts = exact.map((x) => Math.floor(x / 1000) * 1000);
	let chunks = Math.floor((total - amounts.reduce((a, b) => a + b, 0)) / 1000);
	const order = exact.map((x, i) => [x - amounts[i], i]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
	for (const [, i] of order) if (chunks-- > 0) amounts[i] += 1000;
	void creditor;
	return { amounts, residue: total - amounts.reduce((a, b) => a + b, 0) };
}

/** In-memory bills API. `as.id` switches the signed-in user mid-test. */
async function fakeBills(
	page: Page,
	opts: { bank?: boolean; event?: Json; pageSize?: number } = {}
) {
	const as = { id: 'u1' };
	const me: Record<string, Json> = {};
	for (const id of Object.keys(PEOPLE)) {
		me[id] = {
			id,
			display_name: PEOPLE[id],
			email: `${id}@example.com`,
			email_verified: true,
			has_password: true,
			is_root: id === 'u1',
			can_invite: true,
			bank:
				opts.bank === false && id === 'u1'
					? null
					: { bin: '970436', account_no: '0123456789', account_name: 'NGUYEN VAN AN' },
			pay_qr_url: null,
			created_at: '2026-12-01T00:00:00Z',
			impersonated_by: null
		};
	}
	const bills = new Map<string, Json & { shares: Share[]; log: Json[] }>();
	const sent: { method: string; path: string; search: string; body: unknown; type: string }[] = [];
	let seq = 0;
	/** qrNotFound: the next uploads have no readable QR (SPEC v0.17). */
	const flags = { qrNotFound: false, expired: false };
	const now = () => new Date(Date.UTC(2026, 11, 6, 12, seq++)).toISOString();

	const view = (b: Json & { shares: Share[]; log: Json[] }) => {
		const debtors = b.shares.filter((s) => !s.is_creditor);
		const paid = debtors.filter((s) => s.status === 'paid').length;
		const state = b.voided_at !== null ? 'voided' : paid === debtors.length ? 'settled' : 'open';
		return {
			...b,
			state,
			paid_count: paid,
			share_count: debtors.length,
			my_share: b.shares.find((s) => s.debtor.id === as.id) ?? null,
			editable: (b.creditor as Json).id === as.id && b.voided_at === null && paid === 0
		};
	};
	const build = (draft: Json, id: string, no: number) => {
		const parts = draft.participants as Part[];
		const { amounts, residue } = split(
			draft.total_vnd as number,
			parts,
			draft.split as string,
			as.id
		);
		return {
			id,
			no,
			title: draft.title,
			total_vnd: draft.total_vnd,
			split: draft.split,
			creditor: ref(as.id),
			event: draft.event_id
				? { id: draft.event_id, title: 'Cầu lông T7', starts_at: '2026-12-12T12:00:00Z' }
				: null,
			creditor_residue_vnd: residue,
			voided_at: null,
			created_at: now(),
			shares: parts.map((p, i) => ({
				debtor: ref(p.user_id),
				units: p.units ?? 1,
				amount_vnd: amounts[i],
				status: p.user_id === as.id ? 'paid' : 'unpaid',
				status_set_by: null,
				status_set_at: null,
				is_creditor: p.user_id === as.id
			})) as Share[],
			log: [] as Json[]
		};
	};
	const logEntry = (kind: string, debtor: string | null = null, payload: Json = {}) => ({
		id: ++seq,
		at: now(),
		actor: ref(as.id),
		kind,
		debtor: debtor === null ? null : ref(debtor),
		payload
	});

	await page.route(
		(u) => u.pathname.startsWith('/api/'),
		async (route: Route) => {
			const req = route.request();
			const path = new URL(req.url()).pathname;
			const type = (req.headers()['content-type'] ?? '').split(';')[0];
			const body =
				type === 'application/json' && req.postData() ? (req.postDataJSON() as Json) : null;
			sent.push({ method: req.method(), path, search: new URL(req.url()).search, body, type });
			if (req.method() === 'PUT' && path === '/api/me/pay-qr') {
				if (flags.qrNotFound) return route.fulfill(problem(422, 'qr_not_found'));
				if (!['image/png', 'image/jpeg'].includes(type))
					return route.fulfill(problem(415, 'unsupported_media_type'));
				me[as.id] = { ...me[as.id], pay_qr_url: PNG_URL };
				return route.fulfill({ json: me[as.id] });
			}
			if (csrfRejected(req)) return route.fulfill(problem(415, 'unsupported_media_type'));
			if (flags.expired) return route.fulfill(problem(401, 'unauthenticated'));
			const m = /^\/api\/bills\/([^/]+)(\/.*)?$/.exec(path);
			const b = m && m[1] !== 'preview' ? bills.get(m[1]) : undefined;
			const k = `${req.method()} ${path.replace(/\/bills\/b\d+/, '/bills/:id').replace(/\/shares\/u\d+/, '/shares/:d')}`;
			switch (k) {
				case 'GET /api/me':
					return route.fulfill({ json: me[as.id] });
				case 'PATCH /api/me':
					me[as.id] = { ...me[as.id], ...body };
					return route.fulfill({ json: me[as.id] });
				case 'GET /api/users':
					return route.fulfill({ json: Object.keys(PEOPLE).map(ref) });
				case 'GET /api/banks':
					return route.fulfill({ json: BANKS });
				case 'GET /api/events/e1':
					return route.fulfill({ json: opts.event ?? {} });
				case 'POST /api/bills/preview': {
					const parts = body?.participants as Part[];
					const { amounts, residue } = split(
						body?.total_vnd as number,
						parts,
						body?.split as string,
						as.id
					);
					return route.fulfill({
						json: {
							shares: parts.map((p, i) => ({
								user_id: p.user_id,
								units: p.units ?? 1,
								amount_vnd: amounts[i],
								is_creditor: p.user_id === as.id
							})),
							creditor_residue_vnd: residue
						}
					});
				}
				case 'POST /api/bills': {
					if (me[as.id].bank === null && me[as.id].pay_qr_url === null)
						return route.fulfill(problem(409, 'creditor_no_payment'));
					const id = `b${bills.size + 1}`;
					const bill = build(body as Json, id, bills.size + 1);
					// SPEC v0.20 C6: remind=true emails every debtor with a share; the log says how many.
					const remind = new URL(req.url()).searchParams.get('remind') === 'true';
					const reminded = remind
						? bill.shares.filter((s) => !s.is_creditor && s.amount_vnd > 0).length
						: 0;
					bill.log.push(logEntry('created', null, { draft: body, reminded }));
					bills.set(id, bill);
					return route.fulfill({ status: 201, json: view(bill) });
				}
				case 'GET /api/bills': {
					const all = [...bills.values()].reverse().map(view);
					const size = opts.pageSize ?? all.length;
					const from = Number(new URL(req.url()).searchParams.get('cursor') ?? 0);
					const next = from + size < all.length ? String(from + size) : null;
					return route.fulfill({
						json: { items: all.slice(from, from + size), next_cursor: next }
					});
				}
				case 'GET /api/bills/:id':
					return b ? route.fulfill({ json: view(b) }) : route.fulfill(problem(404, 'not_found'));
				case 'PUT /api/bills/:id': {
					if (!b) return route.fulfill(problem(404, 'not_found'));
					const next = {
						...build(body as Json, b.id as string, b.no as number),
						log: b.log,
						created_at: b.created_at
					};
					next.log.push(logEntry('edited'));
					bills.set(b.id as string, next);
					return route.fulfill({ json: view(next) });
				}
				case 'POST /api/bills/:id/void':
					if (!b) return route.fulfill(problem(404, 'not_found'));
					b.voided_at = now();
					b.log.push(logEntry('voided', null, body ?? {}));
					return route.fulfill({ json: view(b) });
				case 'PUT /api/bills/:id/shares/:d/status': {
					const debtor = path.split('/')[5];
					const s = b?.shares.find((x) => x.debtor.id === debtor);
					if (!b || !s) return route.fulfill(problem(404, 'not_found'));
					if (s.status !== body?.status) {
						s.status = body?.status as Share['status'];
						s.status_set_by = ref(as.id);
						s.status_set_at = now();
						b.log.push(logEntry(`share_${s.status}`, debtor));
					}
					return route.fulfill({ json: view(b) });
				}
				case 'GET /api/bills/:id/shares/:d/payment': {
					const s = b?.shares.find((x) => x.debtor.id === path.split('/')[5]);
					if (!b || !s) return route.fulfill(problem(404, 'not_found'));
					return route.fulfill({
						json: {
							method: 'vietqr',
							amount_vnd: s.amount_vnd,
							memo: `SNC B${String(b.no)} ${PEOPLE[s.debtor.id].toUpperCase()}`,
							vietqr: {
								payload: '00020101021238570010A000000727',
								bank: BANKS[0],
								account_no: '0123456789',
								account_name: 'NGUYEN VAN AN'
							},
							image_url: null
						}
					});
				}
			}
			return route.fulfill(problem(501, 'not_implemented'));
		}
	);
	return { as, sent, bills, me, flags };
}

async function fillEqualBill(page: Page, total = '300k') {
	await page.getByLabel('Tên', { exact: true }).fill('Tiền sân T7');
	await page.getByLabel('Tổng tiền (₫)').fill(total);
	await page.getByRole('checkbox', { name: 'Minh' }).check();
	await page.getByRole('checkbox', { name: 'Lan' }).check();
}

test('no payment method: the form is a prompt, setup returns to it (C1, A7)', async ({ page }) => {
	const api = await fakeBills(page, { bank: false });
	await page.goto('/bills/new');
	await expect(page.getByLabel('Tổng tiền (₫)')).toHaveCount(0);
	await page.getByRole('link', { name: 'Thêm cách nhận tiền' }).click();
	await expect(page).toHaveURL(/\/me\/payment\?next=%2Fbills%2Fnew$/);

	await page.getByRole('searchbox', { name: 'Ngân hàng' }).fill('vcb');
	await page.getByRole('button', { name: /Vietcombank/ }).click();
	await page.getByLabel('Số tài khoản').fill('0123456789');
	await page.getByLabel('Tên chủ tài khoản').fill('Nguyễn Văn An');
	await page.getByRole('button', { name: 'Lưu tài khoản' }).click();
	await expect(page.getByText('Đã lưu tài khoản.')).toBeVisible();
	expect(api.sent.find((c) => c.method === 'PATCH')?.body).toEqual({
		bank: { bin: '970436', account_no: '0123456789', account_name: 'Nguyễn Văn An' }
	});

	await page.getByRole('link', { name: 'Tiếp tục' }).click();
	await expect(page).toHaveURL(/\/bills\/new$/);
	await expect(page.getByLabel('Tổng tiền (₫)')).toBeVisible();
});

test('QR image upload: pre-checks the file, sends raw bytes with its type (G2)', async ({
	page
}) => {
	const api = await fakeBills(page, { bank: false });
	await page.goto('/me/payment');
	const input = page.getByLabel('Chọn ảnh mã QR (PNG/JPEG, tối đa 1 MB)');
	await input.setInputFiles({
		name: 'qr.gif',
		mimeType: 'image/gif',
		buffer: Buffer.from('GIF89a......')
	});
	await expect(page.getByRole('alert')).toHaveText('Chỉ nhận ảnh PNG hoặc JPEG.');
	// The name lies; magic bytes decide.
	api.flags.qrNotFound = true;
	await input.setInputFiles({ name: 'icon.png', mimeType: 'image/png', buffer: PNG_1PX });
	await page.getByRole('button', { name: 'Lưu ảnh' }).click();
	await expect(page.getByRole('alert')).toHaveText(
		'Không tìm thấy mã QR trong ảnh. Hãy chọn ảnh chụp rõ mã QR.'
	);
	api.flags.qrNotFound = false;
	await input.setInputFiles({ name: 'qr.jpg', mimeType: 'image/jpeg', buffer: PNG_1PX });
	await page.getByRole('button', { name: 'Lưu ảnh' }).click();
	await expect(page.getByText('Đã lưu. Đây là mã người trả sẽ quét.')).toBeVisible();
	// What payers see: the server's cropped image, not the local file.
	await expect(page.getByRole('img', { name: 'Mã QR nhận tiền của bạn' })).toHaveAttribute(
		'src',
		PNG_URL
	);
	expect(api.sent.find((c) => c.path === '/api/me/pay-qr')?.type).toBe('image/png');
});

test('creditor: equal split with live preview, mark paid, void (C1, C3, C7)', async ({ page }) => {
	const api = await fakeBills(page);
	await page.goto('/bills/new');
	await fillEqualBill(page, '100.000');
	// 100,000 / 3 → 34,000 + 33,000 + 33,000 = 100,000 (largest remainder, earliest wins the tie)
	const people = page.getByRole('group', { name: /Người trả/ });
	await expect(people.getByRole('listitem').filter({ hasText: 'An (bạn)' })).toContainText(
		'34.000'
	);
	await expect(people.getByRole('listitem').filter({ hasText: 'Minh' })).toContainText('33.000');
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();

	await expect(page).toHaveURL(/\/bills\/b1$/);
	await expect(page.getByRole('heading', { name: 'Tiền sân T7' })).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Đã trả 0/2' })).toBeVisible();
	expect(api.sent.find((c) => c.method === 'POST' && c.path === '/api/bills')?.body).toEqual({
		title: 'Tiền sân T7',
		total_vnd: 100000,
		split: 'equal',
		event_id: null,
		participants: [
			{ user_id: 'u1', units: 1 },
			{ user_id: 'u2', units: 1 },
			{ user_id: 'u3', units: 1 }
		]
	});

	// C6 (v0.20): no reminder button; the box was left unticked, so no remind flag and a plain history line.
	expect(api.sent.find((c) => c.method === 'POST' && c.path === '/api/bills')?.search).toBe('');
	await expect(page.getByRole('button', { name: /Nhắc/ })).toHaveCount(0);
	await expect(page.getByRole('listitem').filter({ hasText: 'An tạo hoá đơn' })).not.toContainText(
		'email'
	);

	await page.getByRole('button', { name: 'Minh đã trả' }).click();
	await expect(page.getByRole('heading', { name: 'Đã trả 1/2' })).toBeVisible();
	await expect(page.getByText('An đánh dấu Minh đã trả')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Sửa hoá đơn' })).toHaveCount(0); // C7: a share is paid

	await page.getByRole('button', { name: 'Huỷ hoá đơn…' }).click();
	await page.getByLabel('Lý do (không bắt buộc)').fill('nhập sai');
	await page.getByRole('button', { name: 'Huỷ hoá đơn', exact: true }).click();
	await expect(page.locator('.banner')).toHaveText('Đã huỷ');
	await expect(page.getByText('An huỷ hoá đơn: nhập sai')).toBeVisible();
});

test('"Gửi email nhắc" is off by default; ticked, the bill is created with remind=true (C6)', async ({
	page
}) => {
	const api = await fakeBills(page);
	await page.goto('/bills/new');
	await fillEqualBill(page, '100.000');
	const remind = page.getByRole('checkbox', { name: 'Gửi email nhắc' });
	await expect(remind).not.toBeChecked();
	await remind.check();
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
	await expect(page).toHaveURL(/\/bills\/b1$/);
	expect(api.sent.find((c) => c.method === 'POST' && c.path === '/api/bills')?.search).toBe(
		'?remind=true'
	);
	await expect(page.getByText('An tạo hoá đơn, đã gửi email nhắc cho 2 người')).toBeVisible();
	// Not offered on edit: nothing is sent then.
	await page.getByRole('link', { name: 'Sửa hoá đơn' }).click();
	await expect(page.getByLabel('Tên', { exact: true })).toHaveValue('Tiền sân T7');
	await expect(page.getByRole('checkbox', { name: 'Gửi email nhắc' })).toHaveCount(0);
});

test('exact split: no total to type, it is the sum of the amounts', async ({ page }) => {
	const api = await fakeBills(page);
	await page.goto('/bills/new');
	await page.getByLabel('Tên', { exact: true }).fill('Ăn tối');
	await page.getByRole('checkbox', { name: 'Minh' }).check();
	await page.getByRole('checkbox', { name: 'Lan' }).check();
	await page.getByRole('checkbox', { name: 'An (bạn)' }).uncheck();
	await page.getByText('Nhập từng người').click();
	await expect(page.getByLabel('Tổng tiền (₫)')).toHaveCount(0);
	await page.getByLabel('Số tiền của Minh').fill('100k');
	await expect(page.getByRole('button', { name: 'Tạo hoá đơn' })).toBeDisabled(); // Lan is blank
	await page.getByLabel('Số tiền của Lan').pressSequentially('150000');
	await expect(page.getByLabel('Số tiền của Minh')).toHaveValue('100.000');
	await expect(page.getByLabel('Số tiền của Lan')).toHaveValue('150.000');
	await expect(page.getByRole('status')).toHaveText(/Tổng tiền:\s*250.000\s₫/);
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
	await expect(page).toHaveURL(/\/bills\/b1$/);
	expect(api.sent.find((c) => c.method === 'POST' && c.path === '/api/bills')?.body).toMatchObject({
		split: 'exact',
		total_vnd: 250000
	});
});

test('money fields group digits while typing; back to equal keeps the sum as total', async ({
	page
}) => {
	await fakeBills(page);
	await page.goto('/bills/new');
	const total = page.getByLabel('Tổng tiền (₫)');
	await total.pressSequentially('1250000');
	await expect(total).toHaveValue('1.250.000');
	await total.fill('');
	await total.pressSequentially('300k');
	await expect(total).toHaveValue('300.000');
	await total.fill('');
	await page.getByRole('checkbox', { name: 'An (bạn)' }).uncheck();
	await page.getByRole('checkbox', { name: 'Minh' }).check();
	await page.getByText('Nhập từng người').click();
	await page.getByLabel('Số tiền của Minh').fill('80k');
	await page.getByText('Chia đều').click();
	await expect(page.getByLabel('Tổng tiền (₫)')).toHaveValue('80.000');
});

test('debtor: sees the VietQR and memo, taps Đã trả (C2)', async ({ page }) => {
	const api = await fakeBills(page);
	await page.goto('/bills/new');
	await fillEqualBill(page);
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
	await expect(page).toHaveURL(/\/bills\/b1$/);

	api.as.id = 'u2';
	await page.reload();
	await expect(page.getByRole('heading', { name: 'Bạn cần trả' })).toBeVisible();
	await expect(page.getByRole('img', { name: 'Mã VietQR trả An' })).toBeVisible();
	await expect(page.getByText('SNC B1 MINH')).toBeVisible();
	await page.getByRole('button', { name: 'Đã trả' }).click();
	await expect(page.getByRole('heading', { name: 'Bạn đã trả' })).toBeVisible();
	await expect(page.getByText('Minh báo đã trả')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Minh đã trả' })).toHaveCount(0); // not the creditor
});

test('from an event: going attendees with their guests, host only if they went (B10)', async ({
	page
}) => {
	const rsvp = (id: string, status: string, units = 1) => ({
		user: ref(id),
		guests: units - 1,
		units,
		status,
		joined_at: '2026-12-01T00:00:00Z',
		left_at: null
	});
	await fakeBills(page, {
		event: {
			id: 'e1',
			title: 'Cầu lông T7',
			roster: [
				rsvp('u2', 'going', 2),
				rsvp('u3', 'waitlist'),
				{ ...rsvp('u2', 'going'), user: { id: 'u9', display_name: 'Tú', active: false } }
			]
		}
	});
	await page.goto('/bills/new?event=e1');
	await expect(page.getByLabel('Tên', { exact: true })).toHaveValue('Cầu lông T7');
	await expect(page.getByRole('checkbox', { name: 'Minh' })).toBeChecked();
	await expect(page.getByRole('checkbox', { name: 'Lan' })).not.toBeChecked();
	await expect(page.getByRole('checkbox', { name: 'An (bạn)' })).not.toBeChecked();
	await expect(page.getByRole('group', { name: 'Số suất của Minh' })).toContainText('2');
	await expect(page.getByRole('note')).toHaveText('Không thêm được Tú: không còn là thành viên.');
});

test('from an event as an attendee, not the host: prefilled, and the creator is the creditor (v0.21 B10)', async ({
	page
}) => {
	const rsvp = (id: string, units = 1) => ({
		user: ref(id),
		guests: units - 1,
		units,
		status: 'going',
		joined_at: '2026-12-01T00:00:00Z',
		left_at: null
	});
	const api = await fakeBills(page, {
		event: { id: 'e1', title: 'Cầu lông T7', host: ref('u2'), roster: [rsvp('u2'), rsvp('u1', 2)] }
	});
	await page.goto('/bills/new?event=e1');
	await expect(page.getByLabel('Tên', { exact: true })).toHaveValue('Cầu lông T7');
	await expect(page.getByRole('checkbox', { name: 'An (bạn)' })).toBeChecked();
	await expect(page.getByRole('checkbox', { name: 'Minh' })).toBeChecked();
	await page.getByLabel('Tổng tiền (₫)').fill('90.000');
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
	await expect(page).toHaveURL(/\/bills\/b1$/);
	await expect(page.locator('.meta')).toContainText('Người nhận: bạn');
	expect(api.sent.find((c) => c.method === 'POST' && c.path === '/api/bills')?.body).toMatchObject({
		event_id: 'e1',
		participants: [
			{ user_id: 'u1', units: 2 },
			{ user_id: 'u2', units: 1 }
		]
	});
});

test('a mutation after the session ended goes to login and back here', async ({ page }) => {
	const api = await fakeBills(page);
	await page.goto('/bills/new');
	await fillEqualBill(page);
	await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
	await expect(page).toHaveURL(/\/bills\/b1$/);
	api.flags.expired = true;
	await page.getByRole('button', { name: 'Minh đã trả' }).click();
	await expect(page).toHaveURL(/\/login\?next=%2Fbills%2Fb1$/);
});

test('a fetch outside a load after the session ended also goes to login and back here', async ({
	page
}) => {
	const api = await fakeBills(page, { pageSize: 1 });
	for (const title of ['Một', 'Hai']) {
		await page.goto('/bills/new');
		await fillEqualBill(page);
		await page.getByLabel('Tên', { exact: true }).fill(title);
		await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
		await expect(page).toHaveURL(/\/bills\/b\d$/);
	}
	await page.goto('/bills');
	await expect(page.getByRole('link', { name: /Hai/ })).toBeVisible();
	api.flags.expired = true;
	await page.getByRole('button', { name: 'Xem thêm' }).click();
	await expect(page).toHaveURL(/\/login\?next=%2Fbills$/);
});

test('bill list: "Xem thêm" loads the next page', async ({ page }) => {
	await fakeBills(page, { pageSize: 1 });
	for (const title of ['Một', 'Hai']) {
		await page.goto('/bills/new');
		await fillEqualBill(page);
		await page.getByLabel('Tên', { exact: true }).fill(title);
		await page.getByRole('button', { name: 'Tạo hoá đơn' }).click();
		await expect(page).toHaveURL(/\/bills\/b\d$/);
	}
	await page.goto('/bills');
	await expect(page.getByRole('link', { name: /Hai/ })).toBeVisible();
	await expect(page.getByRole('link', { name: /Một/ })).toHaveCount(0);
	await page.getByRole('button', { name: 'Xem thêm' }).click();
	await expect(page.getByRole('link', { name: /Một/ })).toBeVisible();
	await expect(page.getByRole('button', { name: 'Xem thêm' })).toHaveCount(0);
});
