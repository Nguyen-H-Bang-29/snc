/** Month grid math on plain "YYYY-MM-DD" keys (no time zone involved once a key exists). */

export interface YearMonth {
	readonly year: number;
	/** 1–12 */
	readonly month: number;
}

export interface DayCell {
	readonly key: string;
	readonly day: number;
	readonly inMonth: boolean;
}

/** Monday-first, as on Vietnamese calendars. */
export const WEEKDAY_LABELS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'] as const;

const pad = (n: number): string => String(n).padStart(2, '0');

function keyOf(d: Date): string {
	return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

export function monthOfKey(key: string): YearMonth {
	const [year, month] = key.split('-').map(Number);
	return { year, month };
}

export function addMonths(ym: YearMonth, delta: number): YearMonth {
	const i = ym.year * 12 + (ym.month - 1) + delta;
	return { year: Math.floor(i / 12), month: (((i % 12) + 12) % 12) + 1 };
}

export function compareMonths(a: YearMonth, b: YearMonth): number {
	return a.year * 12 + a.month - (b.year * 12 + b.month);
}

/** Whole weeks (Mon–Sun) covering the month; leading/trailing days belong to adjacent months. */
export function monthGrid(ym: YearMonth): DayCell[][] {
	const first = new Date(Date.UTC(ym.year, ym.month - 1, 1));
	const offset = (first.getUTCDay() + 6) % 7; // Mon = 0
	const daysInMonth = new Date(Date.UTC(ym.year, ym.month, 0)).getUTCDate();
	const weeks = Math.ceil((offset + daysInMonth) / 7);

	return Array.from({ length: weeks }, (_, w) =>
		Array.from({ length: 7 }, (_, d) => {
			const date = new Date(Date.UTC(ym.year, ym.month - 1, 1 + w * 7 + d - offset));
			return {
				key: keyOf(date),
				day: date.getUTCDate(),
				inMonth: date.getUTCMonth() === ym.month - 1
			};
		})
	);
}
