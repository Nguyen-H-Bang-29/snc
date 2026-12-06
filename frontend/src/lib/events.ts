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

/** "6/12", or "6" when uncapped (capacity null = unlimited, SPEC §4 RSVP). */
export function spotsLabel(goingUnits: number, capacity: number | null): string {
	return capacity === null ? String(goingUnits) : `${goingUnits}/${capacity}`;
}
