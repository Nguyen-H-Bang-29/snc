import { describe, expect, it } from 'vitest';
import { dayKey, formatDateTime, formatDayKey, formatTime, formatVnd } from './format';

const NBSP = '\xa0';

describe('formatVnd', () => {
	it('groups thousands with dots and appends ₫ after a non-breaking space', () => {
		expect(formatVnd(120000)).toBe(`120.000${NBSP}₫`);
		expect(formatVnd(0)).toBe(`0${NBSP}₫`);
		expect(formatVnd(1_000_000_000_000)).toBe(`1.000.000.000.000${NBSP}₫`);
	});

	it('rejects non-integers instead of rounding money', () => {
		expect(() => formatVnd(1000.5)).toThrow(RangeError);
	});
});

describe('display time zone (UTC+7)', () => {
	it('puts 17:30Z on the next local day', () => {
		expect(dayKey('2026-12-12T17:30:00Z')).toBe('2026-12-13');
		expect(formatTime('2026-12-12T17:30:00Z')).toBe('00:30');
	});

	it('keeps 16:59Z on the same local day', () => {
		expect(dayKey('2026-12-12T16:59:00Z')).toBe('2026-12-12');
	});

	it('labels a day key with its Vietnamese weekday', () => {
		expect(formatDayKey('2026-12-12')).toBe('Thứ Bảy, 12/12');
	});
});

describe('formatDateTime', () => {
	it('shows local day/month and time', () => {
		expect(formatDateTime('2026-12-12T17:30:00Z')).toBe('13/12 00:30');
	});
});
