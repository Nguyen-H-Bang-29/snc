/** Display helpers. All instants are shown in Asia/Ho_Chi_Minh (SPEC §4 Time), whatever the device tz. */

export const DISPLAY_TZ = 'Asia/Ho_Chi_Minh';

const NBSP = '\xa0';
const groupVnd = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 0 });

/**
 * Integer VND → "120.000 ₫" (non-breaking space). Never rounds: the API's Vnd is int64 but capped at
 * 1e12, well inside Number.MAX_SAFE_INTEGER, so `number` is exact.
 */
export function formatVnd(amount: number): string {
	if (!Number.isSafeInteger(amount))
		throw new RangeError(`VND must be a safe integer, got ${amount}`);
	return `${groupVnd.format(amount)}${NBSP}₫`;
}

const keyFmt = new Intl.DateTimeFormat('en-CA', {
	timeZone: DISPLAY_TZ,
	year: 'numeric',
	month: '2-digit',
	day: '2-digit'
});
const timeFmt = new Intl.DateTimeFormat('en-GB', {
	timeZone: DISPLAY_TZ,
	hour: '2-digit',
	minute: '2-digit',
	hourCycle: 'h23'
});
const dayFmt = new Intl.DateTimeFormat('vi-VN', {
	timeZone: DISPLAY_TZ,
	weekday: 'long',
	day: '2-digit',
	month: '2-digit'
});

/** Calendar day ("YYYY-MM-DD") of an instant, in the display tz. */
export function dayKey(instant: string | Date): string {
	return keyFmt.format(new Date(instant));
}

/** "HH:mm" (24 h) in the display tz. */
export function formatTime(instant: string | Date): string {
	return timeFmt.format(new Date(instant));
}

/** "19:00–21:00" (en dash) when the event has an end, else "19:00" (SPEC §4 End time). */
export function formatTimeRange(
	start: string | Date,
	end: string | Date | null | undefined
): string {
	return end === null || end === undefined
		? formatTime(start)
		: `${formatTime(start)}–${formatTime(end)}`;
}

/** e.g. "Thứ Bảy, 12/12" for a day key. Noon UTC keeps the date stable in UTC+7. */
export function formatDayKey(key: string): string {
	const label = dayFmt.format(new Date(`${key}T12:00:00Z`));
	return label.charAt(0).toUpperCase() + label.slice(1);
}

/** "06/12 19:30" in the display tz (for expiries and similar). */
export function formatDateTime(instant: string | Date): string {
	const [, m, d] = dayKey(instant).split('-');
	return `${d}/${m} ${formatTime(instant)}`;
}
