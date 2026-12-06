import { describe, expect, it } from 'vitest';
import type { Schemas } from '#lib/api/client.js';
import {
	billFormFrom,
	billFromEvent,
	blankBill,
	caretAfterDigits,
	exactTotal,
	logText,
	missingPeople,
	parseVnd,
	remindText,
	toDraft,
	typedVnd,
	type BillFormState
} from './bills';

const u = (id: string, display_name = id) => ({ id, display_name, active: true });
const me = u('u1', 'An');
const users = [me, u('u2', 'Minh'), u('u3', 'Lan')];

describe('parseVnd', () => {
	it('reads plain, grouped and k-suffixed amounts', () => {
		expect(parseVnd('120000')).toBe(120000);
		expect(parseVnd(' 120.000 ')).toBe(120000);
		expect(parseVnd('1,200,000')).toBe(1200000);
		expect(parseVnd('120k')).toBe(120000);
		expect(parseVnd('0')).toBe(0);
	});
	it('rejects fractions, signs, bad grouping and overflow', () => {
		for (const bad of ['', '1.5k', '-5', '12.34', '1.2345', 'abc', '10000000000001']) {
			expect(parseVnd(bad), bad).toBeUndefined();
		}
	});
});

describe('typedVnd', () => {
	it('groups digits as they are typed', () => {
		expect(typedVnd('')).toBe('');
		expect(typedVnd('1')).toBe('1');
		expect(typedVnd('1200')).toBe('1.200');
		expect(typedVnd('1.2000')).toBe('12.000'); // a digit typed mid-group regroups
		expect(typedVnd('120.00')).toBe('12.000'); // a digit deleted regroups
		expect(typedVnd('1200000')).toBe('1.200.000');
	});
	it('expands a trailing k, drops junk and leading zeros, caps the length', () => {
		expect(typedVnd('120k')).toBe('120.000');
		expect(typedVnd('1.5k')).toBe('15.000');
		expect(typedVnd('k')).toBe('');
		expect(typedVnd('0k')).toBe('0');
		expect(typedVnd('-12a3')).toBe('123');
		expect(typedVnd('007')).toBe('7');
		expect(typedVnd('0')).toBe('0');
		expect(typedVnd('99999999999999')).toBe('9.999.999.999.999');
	});
	it('always yields something parseVnd reads', () => {
		for (const raw of ['1', '1234', '120k', '1.2.3.4', '0']) {
			expect(parseVnd(typedVnd(raw)), raw).toBeDefined();
		}
	});
	it('puts the caret back after the same digit', () => {
		expect(caretAfterDigits('1.200', 0)).toBe(0);
		expect(caretAfterDigits('1.200', 1)).toBe(1);
		expect(caretAfterDigits('1.200', 2)).toBe(3);
		expect(caretAfterDigits('1.200', 9)).toBe(5);
	});
});

describe('toDraft', () => {
	const base = (over: Partial<BillFormState> = {}): BillFormState => ({
		...blankBill(users, me),
		title: 'Sân T7',
		total: '300k',
		...over
	});
	const pick = (f: BillFormState, ids: string[], amounts: Record<string, string> = {}) => ({
		...f,
		rows: f.rows.map((r) => ({
			...r,
			selected: ids.includes(r.user.id),
			amount: amounts[r.user.id] ?? ''
		}))
	});

	it('needs a non-creditor participant', () => {
		expect(toDraft(base(), 'u1')).toBeNull();
		expect(toDraft(pick(base(), ['u1', 'u2']), 'u1')).toEqual({
			title: 'Sân T7',
			total_vnd: 300000,
			split: 'equal',
			event_id: null,
			participants: [
				{ user_id: 'u1', units: 1 },
				{ user_id: 'u2', units: 1 }
			]
		});
	});
	it('exact split: the total is the sum of the amounts, the total field is ignored', () => {
		const f = pick(base({ split: 'exact', total: '' }), ['u2', 'u3'], {
			u2: '100k',
			u3: '150.000'
		});
		expect(exactTotal(f)).toBe(250000);
		const d = toDraft(f, 'u1');
		expect(d?.total_vnd).toBe(250000);
		expect(d?.participants).toEqual([
			{ user_id: 'u2', amount_vnd: 100000 },
			{ user_id: 'u3', amount_vnd: 150000 }
		]);
	});
	it('exact split: needs every amount readable and a positive sum', () => {
		const blank = pick(base({ split: 'exact' }), ['u2', 'u3'], { u2: '100k' });
		expect(exactTotal(blank)).toBeUndefined();
		expect(toDraft(blank, 'u1')).toBeNull();
		const zero = pick(base({ split: 'exact' }), ['u2', 'u3'], { u2: '0', u3: '0' });
		expect(toDraft(zero, 'u1')).toBeNull();
	});
	it('rejects a blank title or total', () => {
		expect(toDraft(pick(base({ title: '  ' }), ['u2']), 'u1')).toBeNull();
		expect(toDraft(pick(base({ total: '0' }), ['u2']), 'u1')).toBeNull();
	});
});

describe('prefill', () => {
	const rsvp = (user: Schemas['UserRef'], status: 'going' | 'waitlist', units = 1) => ({
		user,
		guests: units - 1,
		units,
		status,
		joined_at: '2026-12-01T00:00:00Z',
		left_at: null
	});
	it('picks going attendees with their units; the host only if they went', () => {
		const event = {
			id: 'e1',
			title: 'Cầu lông',
			roster: [rsvp(users[1], 'going', 3), rsvp(users[2], 'waitlist')]
		};
		const f = billFromEvent(event as unknown as Schemas['Event'], users, me);
		expect(f.eventId).toBe('e1');
		expect(f.rows.map((r) => [r.user.id, r.selected, r.units])).toEqual([
			['u1', false, 1],
			['u2', true, 3],
			['u3', false, 1]
		]);
	});
	it('edits start from the saved shares', () => {
		const share = (d: Schemas['UserRef'], amount: number) => ({
			debtor: d,
			units: 1,
			amount_vnd: amount
		});
		const bill = {
			title: 'X',
			total_vnd: 300000,
			split: 'exact',
			event: null,
			shares: [share(users[1], 100000), share(users[2], 200000)]
		};
		const f = billFormFrom(bill as unknown as Schemas['Bill'], users, me);
		expect(f.rows.map((r) => [r.user.id, r.selected, r.amount])).toEqual([
			['u1', false, ''],
			['u2', true, '100.000'],
			['u3', true, '200.000']
		]);
		expect(f.total).toBe('300.000');
	});
});

describe('missingPeople', () => {
	it('names people the form cannot list (no longer active members)', () => {
		const gone = u('u9', 'Tú');
		expect(missingPeople([users[1], gone, me], users, me)).toEqual(['Tú']);
		expect(missingPeople([users[1]], users, me)).toEqual([]);
	});
});

describe('texts', () => {
	const entry = (
		kind: string,
		actor: Schemas['UserRef'],
		debtor: Schemas['UserRef'] | null = null,
		payload = {}
	) =>
		({
			id: 1,
			at: '2026-12-06T12:00:00Z',
			actor,
			kind,
			debtor,
			payload
		}) as Schemas['BillLogEntry'];
	it('history lines say who did what', () => {
		expect(logText(entry('share_paid', users[1], users[1]))).toBe('Minh báo đã trả');
		expect(logText(entry('share_unpaid', me, users[1]))).toBe('An đánh dấu Minh chưa trả');
		expect(logText(entry('voided', me, null, { reason: 'nhập sai' }))).toBe(
			'An huỷ hoá đơn: nhập sai'
		);
	});
	it('remind lists only unpaid debtors', () => {
		const s = (d: Schemas['UserRef'], status: string, is_creditor = false) => ({
			debtor: d,
			amount_vnd: 100000,
			status,
			is_creditor
		});
		const bill = {
			no: 7,
			title: 'Sân',
			shares: [s(me, 'paid', true), s(users[1], 'unpaid'), s(users[2], 'paid')]
		};
		expect(remindText(bill as unknown as Schemas['Bill'], 'https://x/bills/b1')).toBe(
			'Nhắc trả tiền "Sân" (HĐ #7):\n- Minh: 100.000\xa0₫\nQuét mã để trả: https://x/bills/b1'
		);
	});
});
