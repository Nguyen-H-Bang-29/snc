import type { Schemas } from './api/client.js';
import { dayKey, formatTime } from './format.js';

type Event = Schemas['Event'];
export type EventFields = Schemas['EventFields'];
export type RepeatWeeks = 0 | 4 | 8 | 12;

/** What the form edits: strings straight from inputs, local date/time in Asia/Ho_Chi_Minh. */
export interface EventDraft {
	readonly title: string;
	readonly activity: string;
	/** YYYY-MM-DD, local */
	readonly date: string;
	/** HH:mm, local */
	readonly time: string;
	readonly location: string;
	/** '' = unlimited */
	readonly capacity: string;
	readonly notes: string;
}

export const DEFAULT_ACTIVITY = 'Cầu lông';
export const LIMITS = {
	title: 100,
	activity: 50,
	location: 200,
	notes: 2000,
	capacity: 1000
} as const;

/**
 * Local wall-clock → RFC 3339 with the +07:00 offset. A fixed offset is exact here: Vietnam has
 * had no DST since 1975 (IANA tzdata, Asia/Ho_Chi_Minh), which the contract relies on too (repeatEvent).
 */
export function localToIso(date: string, time: string): string {
	if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !/^\d{2}:\d{2}$/.test(time)) {
		throw new RangeError(`bad local date/time: ${date} ${time}`);
	}
	return `${date}T${time}:00+07:00`;
}

export function blankDraft(today: string): EventDraft {
	return {
		title: '',
		activity: DEFAULT_ACTIVITY,
		date: today,
		time: '19:00',
		location: '',
		capacity: '',
		notes: ''
	};
}

export function draftFromEvent(e: Event): EventDraft {
	return {
		title: e.title,
		activity: e.activity,
		date: dayKey(e.starts_at),
		time: formatTime(e.starts_at),
		location: e.location,
		capacity: e.capacity === null ? '' : String(e.capacity),
		notes: e.notes
	};
}

/** null = unlimited; undefined = not a valid capacity (form shows it as invalid). */
export function parseCapacity(raw: string): number | null | undefined {
	const s = raw.trim();
	if (s === '') return null;
	if (!/^\d+$/.test(s)) return undefined;
	const n = Number(s);
	return n >= 1 && n <= LIMITS.capacity ? n : undefined;
}

export function draftValid(d: EventDraft): boolean {
	return (
		d.title.trim().length > 0 &&
		d.location.trim().length > 0 &&
		d.activity.trim().length > 0 &&
		/^\d{4}-\d{2}-\d{2}$/.test(d.date) &&
		/^\d{2}:\d{2}$/.test(d.time) &&
		parseCapacity(d.capacity) !== undefined
	);
}

/** Full field set for createEvent. Caller checks `draftValid` first. */
export function draftToFields(
	d: EventDraft
): Required<Omit<EventFields, 'capacity'>> & { capacity: number | null } {
	const capacity = parseCapacity(d.capacity);
	if (capacity === undefined) throw new RangeError('invalid capacity');
	return {
		title: d.title.trim(),
		activity: d.activity.trim(),
		starts_at: localToIso(d.date, d.time),
		location: d.location.trim(),
		capacity,
		notes: d.notes.trim()
	};
}

/**
 * Only the fields that changed (EventPatch has minProperties: 1, and an untouched capacity must not
 * be re-sent: raising it promotes the waitlist). Instants compare as instants, not strings.
 */
export function eventPatch(original: Event, d: EventDraft): Partial<EventFields> {
	const next = draftToFields(d);
	const patch: Partial<EventFields> = {};
	if (next.title !== original.title) patch.title = next.title;
	if (next.activity !== original.activity) patch.activity = next.activity;
	if (Date.parse(next.starts_at) !== Date.parse(original.starts_at))
		patch.starts_at = next.starts_at;
	if (next.location !== original.location) patch.location = next.location;
	if (next.capacity !== original.capacity) patch.capacity = next.capacity;
	if (next.notes !== original.notes) patch.notes = next.notes;
	return patch;
}
