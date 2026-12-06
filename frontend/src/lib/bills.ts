import type { Schemas } from '#lib/api/client.js';
import { formatDateTime, formatVnd } from '#lib/format.js';

type UserRef = Schemas['UserRef'];
type Bill = Schemas['Bill'];
export type SplitMode = Schemas['SplitMode'];

/** API limits (openapi BillDraft / Participant / Vnd). */
export const BILL_LIMITS = {
	title: 100,
	units: 100,
	participants: 100,
	vnd: 1_000_000_000_000
} as const;

/** Bills per list page (C8 "Xem thêm"). */
export const BILLS_PAGE = 50;

/** One person in the bill form. `amount` is the raw text of the exact-split input. */
export interface BillRow {
	readonly user: UserRef;
	readonly selected: boolean;
	readonly units: number;
	readonly amount: string;
}

export interface BillFormState {
	readonly title: string;
	readonly total: string;
	readonly split: SplitMode;
	readonly rows: readonly BillRow[];
	readonly eventId: string | null;
}

/**
 * Typed money → integer VND. Accepts grouping dots, commas and spaces ("120.000", "120,000") and a
 * "k" suffix (×1,000; how people write amounts in chat: "120k", "1.5k" is rejected, it isn't whole).
 * Returns undefined for anything else (fractions, signs, bad grouping, over the API cap). 0 is valid:
 * an exact share may be 0.
 */
export function parseVnd(raw: string): number | undefined {
	const s = raw.trim().toLowerCase();
	const m = /^(\d{1,3}(?:[., ]\d{3})+|\d+)(k?)$/.exec(s);
	if (m === null) return undefined;
	const n = Number(m[1].replace(/[., ]/g, '')) * (m[2] === 'k' ? 1000 : 1);
	return Number.isSafeInteger(n) && n <= BILL_LIMITS.vnd ? n : undefined;
}

/** Most digits a typed amount keeps (BILL_LIMITS.vnd has 13). */
const MAX_TYPED_DIGITS = 13;

/**
 * Money as the user types it → grouped text ("1200000" → "1.200.000"). A trailing "k" multiplies by
 * 1,000 ("120k" → "120.000"), how people write amounts in chat. Anything but digits is dropped, so
 * the result always parses with parseVnd (or is "").
 */
export function typedVnd(raw: string): string {
	const k = /k\s*$/i.test(raw);
	let digits = raw.replace(/\D/g, '').replace(/^0+(?=\d)/, '');
	if (k && digits !== '' && digits !== '0') digits += '000';
	digits = digits.slice(0, MAX_TYPED_DIGITS);
	return digits.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/** Caret index in `text` just after its `n`th digit (keeps the caret put while dots move). */
export function caretAfterDigits(text: string, n: number): number {
	if (n <= 0) return 0;
	let seen = 0;
	for (let i = 0; i < text.length; i++) {
		if (/\d/.test(text[i]) && ++seen === n) return i + 1;
	}
	return text.length;
}

export const selectedRows = (f: BillFormState): BillRow[] => f.rows.filter((r) => r.selected);

/** Exact split: the bill's total is the sum of the typed amounts (undefined while any is unreadable). */
export function exactTotal(f: BillFormState): number | undefined {
	let sum = 0;
	for (const r of selectedRows(f)) {
		const a = parseVnd(r.amount);
		if (a === undefined) return undefined;
		sum += a;
	}
	return sum;
}

/**
 * The request body, or null while the form can't be sent (same rules as the server's 422s, so the
 * preview isn't asked for drafts it would reject). An exact split sends the sum of its amounts as
 * the total, so it always adds up (SPEC §4: exact must sum to total). The caller is always the creditor.
 */
export function toDraft(f: BillFormState, creditorId: string): Schemas['BillDraft'] | null {
	const title = f.title.trim();
	const total = f.split === 'exact' ? exactTotal(f) : parseVnd(f.total);
	const rows = selectedRows(f);
	if (title === '' || title.length > BILL_LIMITS.title) return null;
	if (total === undefined || total < 1 || total > BILL_LIMITS.vnd) return null;
	if (rows.length === 0 || rows.length > BILL_LIMITS.participants) return null;
	if (!rows.some((r) => r.user.id !== creditorId)) return null;
	const participants = rows.map((r) =>
		f.split === 'equal'
			? { user_id: r.user.id, units: r.units }
			: { user_id: r.user.id, amount_vnd: parseVnd(r.amount) as number }
	);
	return { title, total_vnd: total, split: f.split, event_id: f.eventId, participants };
}

/** Everyone active, creditor first, selected per `pick` (user id → units). */
function rowsFor(
	users: readonly UserRef[],
	me: UserRef,
	pick: ReadonlyMap<string, number>
): BillRow[] {
	const others = users.filter((u) => u.id !== me.id);
	return [me, ...others].map((user) => ({
		user,
		selected: pick.has(user.id),
		units: pick.get(user.id) ?? 1,
		amount: ''
	}));
}

/**
 * People on the source (an event's going roster, or a bill being edited) who aren't active members
 * any more: rowsFor can't list them, so they silently drop out. The page names them instead.
 */
export function missingPeople(
	people: readonly UserRef[],
	users: readonly UserRef[],
	me: UserRef
): string[] {
	const active = new Set([me.id, ...users.map((u) => u.id)]);
	return people.filter((p) => !active.has(p.id)).map((p) => p.display_name);
}

/** C1 standalone: the creditor is selected by default (SPEC §4 Money), nobody else yet. */
export function blankBill(users: readonly UserRef[], me: UserRef): BillFormState {
	return {
		title: '',
		total: '',
		split: 'equal',
		rows: rowsFor(users, me, new Map([[me.id, 1]])),
		eventId: null
	};
}

/**
 * B10: prefill from an event: going attendees with 1 + guests units; the host (creditor) is
 * selected iff they went (SPEC §4 Money). Waitlisted people didn't play, so they aren't picked.
 */
export function billFromEvent(
	event: Schemas['Event'],
	users: readonly UserRef[],
	me: UserRef
): BillFormState {
	const going = event.roster.filter((r) => r.status === 'going');
	const pick = new Map(going.map((r) => [r.user.id, r.units]));
	// A going member missing from listUsers (cut since) can't be billed; keep the list to active users.
	return {
		title: event.title,
		total: '',
		split: 'equal',
		rows: rowsFor(users, me, pick),
		eventId: event.id
	};
}

/** C7 edit: the bill's current draft over the active-user list. */
export function billFormFrom(bill: Bill, users: readonly UserRef[], me: UserRef): BillFormState {
	const byId = new Map(bill.shares.map((s) => [s.debtor.id, s]));
	const rows = rowsFor(users, me, new Map(bill.shares.map((s) => [s.debtor.id, s.units]))).map(
		(r) => {
			const s = byId.get(r.user.id);
			return s === undefined || bill.split === 'equal'
				? r
				: { ...r, amount: typedVnd(String(s.amount_vnd)) };
		}
	);
	return {
		title: bill.title,
		total: typedVnd(String(bill.total_vnd)),
		split: bill.split,
		rows,
		eventId: bill.event?.id ?? null
	};
}

export function stateLabel(state: Schemas['BillState']): string {
	return state === 'open' ? 'Chưa xong' : state === 'settled' ? 'Đã xong' : 'Đã huỷ';
}

/** C6 "Nhắc": text for the group chat, unpaid debtors and their amounts. */
export function remindText(bill: Bill, url: string): string {
	const unpaid = bill.shares.filter((s) => !s.is_creditor && s.status === 'unpaid');
	const lines = unpaid.map((s) => `- ${s.debtor.display_name}: ${formatVnd(s.amount_vnd)}`);
	return [
		`Nhắc trả tiền "${bill.title}" (HĐ #${bill.no}):`,
		...lines,
		`Quét mã để trả: ${url}`
	].join('\n');
}

/** C4 history line, e.g. "Minh đã trả" / "An đánh dấu Minh đã trả". */
export function logText(e: Schemas['BillLogEntry']): string {
	const who = e.actor.display_name;
	switch (e.kind) {
		case 'created':
			return `${who} tạo hoá đơn`;
		case 'edited':
			return `${who} sửa hoá đơn`;
		case 'voided': {
			const reason =
				typeof e.payload.reason === 'string' && e.payload.reason !== ''
					? `: ${e.payload.reason}`
					: '';
			return `${who} huỷ hoá đơn${reason}`;
		}
		case 'share_paid':
		case 'share_unpaid': {
			const verb = e.kind === 'share_paid' ? 'đã trả' : 'chưa trả';
			const debtor = e.debtor?.display_name ?? '?';
			return e.debtor?.id === e.actor.id
				? `${who} báo ${verb}`
				: `${who} đánh dấu ${debtor} ${verb}`;
		}
	}
}

export const logWhen = (e: Schemas['BillLogEntry']): string => formatDateTime(e.at);
