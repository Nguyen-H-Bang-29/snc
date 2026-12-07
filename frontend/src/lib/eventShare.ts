import type { Schemas } from './api/client.js';
import { dayKey, formatDayKey, formatTimeRange } from './format.js';

type Event = Schemas['Event'];

const guestsSuffix = (guests: number): string => (guests > 0 ? ` (+${guests})` : '');

/** Free spots in units, or null when uncapped. Never negative (capacity can be lowered below going). */
export function openSpots(e: Pick<Event, 'capacity' | 'going_units'>): number | null {
	return e.capacity === null ? null : Math.max(0, e.capacity - e.going_units);
}

/**
 * B7: text for Zalo/Messenger with link, time (a range when there is an end), place, roster and open spots. Composed client-side
 * (SPEC §6: no endpoint). Plain text, one fact per line, so it survives any chat app.
 */
export function eventShareText(e: Event, url: string): string {
	const going = e.roster.filter((r) => r.status === 'going');
	const waiting = e.roster.filter((r) => r.status === 'waitlist');
	const spots = openSpots(e);
	const lines = [
		e.cancelled_at === null ? e.title : `[ĐÃ HUỶ] ${e.title}`,
		`${formatDayKey(dayKey(e.starts_at))} lúc ${formatTimeRange(e.starts_at, e.ends_at)}`,
		`Tại: ${e.location}`,
		e.capacity === null
			? `Đã có: ${e.going_units} người`
			: `Đã có: ${e.going_units}/${e.capacity} · còn ${spots} chỗ`
	];
	if (going.length > 0) {
		lines.push(
			'',
			...going.map((r, i) => `${i + 1}. ${r.user.display_name}${guestsSuffix(r.guests)}`)
		);
	}
	if (waiting.length > 0) {
		lines.push(
			`Chờ: ${waiting.map((r) => r.user.display_name + guestsSuffix(r.guests)).join(', ')}`
		);
	}
	lines.push('', `Tham gia: ${url}`);
	return lines.join('\n');
}
