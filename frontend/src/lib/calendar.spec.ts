import { describe, expect, it } from 'vitest';
import { addMonths, compareMonths, monthGrid } from './calendar';

describe('monthGrid', () => {
	it('starts on Monday and pads with adjacent-month days', () => {
		// 1 Dec 2026 is a Tuesday.
		const grid = monthGrid({ year: 2026, month: 12 });
		expect(grid[0][0]).toEqual({ key: '2026-11-30', day: 30, inMonth: false });
		expect(grid[0][1]).toEqual({ key: '2026-12-01', day: 1, inMonth: true });
		expect(grid.at(-1)?.at(-1)).toEqual({ key: '2027-01-03', day: 3, inMonth: false });
		expect(grid.flat().filter((c) => c.inMonth)).toHaveLength(31);
	});

	it('uses 4 rows when a 28-day February starts on Monday', () => {
		expect(monthGrid({ year: 2027, month: 2 })).toHaveLength(4);
	});
});

describe('addMonths / compareMonths', () => {
	it('wraps across years both ways', () => {
		expect(addMonths({ year: 2026, month: 12 }, 1)).toEqual({ year: 2027, month: 1 });
		expect(addMonths({ year: 2026, month: 1 }, -1)).toEqual({ year: 2025, month: 12 });
		expect(compareMonths({ year: 2027, month: 1 }, { year: 2026, month: 12 })).toBeGreaterThan(0);
	});
});
