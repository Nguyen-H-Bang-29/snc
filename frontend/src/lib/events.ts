import { dayKey } from './format';

export interface DayGroup<E> {
	readonly key: string;
	readonly events: readonly E[];
}

/** Groups events (already sorted by starts_at) by display-tz day, preserving order. */
export function groupByDay<E extends { starts_at: string }>(events: readonly E[]): DayGroup<E>[] {
	const groups = new Map<string, E[]>();
	for (const e of events) {
		const key = dayKey(e.starts_at);
		groups.set(key, [...(groups.get(key) ?? []), e]);
	}
	return [...groups].map(([key, list]) => ({ key, events: list }));
}

/**
 * Home shows no cancelled event (SPEC v0.19 B9). `listEvents` leaves them out from openapi 0.19;
 * this keeps home right against an older server too.
 */
export function withoutCancelled<E extends { cancelled_at: string | null }>(
	events: readonly E[]
): E[] {
	return events.filter((e) => e.cancelled_at === null);
}

/** "Vừa diễn ra" on home: started within this window (games are billed the same night). */
const RECENT_WINDOW_MS = 24 * 3600 * 1000;
/** Home is a glance, not a history: older ones are on the events list. */
export const RECENT_EVENT_MAX = 3;

/**
 * Events that started in the last 24 h and weren't cancelled, newest first, at most
 * RECENT_EVENT_MAX. Takes both list scopes, which overlap today (today's games stay "upcoming" until
 * midnight), so duplicates by id are dropped.
 */
export function recentEvents<
	E extends { id: string; starts_at: string; cancelled_at: string | null }
>(events: readonly E[], now: Date): E[] {
	const until = now.getTime();
	const since = until - RECENT_WINDOW_MS;
	const byId = new Map<string, E>();
	for (const e of events) {
		const t = Date.parse(e.starts_at);
		if (e.cancelled_at === null && t <= until && t >= since) byId.set(e.id, e);
	}
	return [...byId.values()]
		.sort((a, b) => Date.parse(b.starts_at) - Date.parse(a.starts_at))
		.slice(0, RECENT_EVENT_MAX);
}

/** "6/12", or "6" when uncapped (capacity null = unlimited, SPEC §4 RSVP). */
export function spotsLabel(goingUnits: number, capacity: number | null): string {
	return capacity === null ? String(goingUnits) : `${goingUnits}/${capacity}`;
}
