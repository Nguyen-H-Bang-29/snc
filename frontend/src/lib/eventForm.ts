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
	/** HH:mm, local time of day; '' = no end time. At or before `time` it is the next day. */
	readonly endTime: string;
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

const DAY_MS = 24 * 3600 * 1000;

/** True when the end is a time of day at or before the start, i.e. on the next day. */
export function endsNextDay(time: string, endTime: string): boolean {
	return endTime !== '' && endTime <= time;
}

/**
 * End time of day → instant (SPEC §4 End time): after the start time it is the same day, at or
 * before it the next day (22:00 to 00:30), so the end is always within 24 h after the start.
 */
export function endToIso(date: string, time: string, endTime: string): string {
	if (!endsNextDay(time, endTime)) return localToIso(date, endTime);
	const next = new Date(Date.parse(`${date}T00:00:00Z`) + DAY_MS).toISOString().slice(0, 10);
	return localToIso(next, endTime);
}

/** The event's end, or null. Absent from responses of a server older than openapi 0.22. */
function endOf(e: { ends_at?: string | null }): string | null {
	return e.ends_at ?? null;
}

export function blankDraft(today: string): EventDraft {
	return {
		title: '',
		activity: DEFAULT_ACTIVITY,
		date: today,
		time: '19:00',
		endTime: '',
		location: '',
		capacity: '',
		notes: ''
	};
}

export function draftFromEvent(e: Event): EventDraft {
	const end = endOf(e);
	return {
		title: e.title,
		activity: e.activity,
		date: dayKey(e.starts_at),
		time: formatTime(e.starts_at),
		endTime: end === null ? '' : formatTime(end),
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
		(d.endTime === '' || /^\d{2}:\d{2}$/.test(d.endTime)) &&
		parseCapacity(d.capacity) !== undefined
	);
}

/** Every field as the form has it (ends_at null = no end). Caller checks `draftValid` first. */
export function draftToFields(d: EventDraft): Required<
	Omit<EventFields, 'capacity' | 'ends_at'>
> & {
	capacity: number | null;
	ends_at: string | null;
} {
	const capacity = parseCapacity(d.capacity);
	if (capacity === undefined) throw new RangeError('invalid capacity');
	return {
		title: d.title.trim(),
		activity: d.activity.trim(),
		starts_at: localToIso(d.date, d.time),
		ends_at: d.endTime === '' ? null : endToIso(d.date, d.time, d.endTime),
		location: d.location.trim(),
		capacity,
		notes: d.notes.trim()
	};
}

/**
 * Fields for createEvent. No end = ends_at left out (the same as null on create), so the request is
 * unchanged for a server older than openapi 0.22.
 */
export function createFields(d: EventDraft): Omit<ReturnType<typeof draftToFields>, 'ends_at'> & {
	ends_at?: string;
} {
	const { ends_at, ...rest } = draftToFields(d);
	return ends_at === null ? rest : { ...rest, ends_at };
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
	// SPEC §4 End time: with ends_at left out, the server moves the end with the start (the duration
	// is kept). Send ends_at only when the form's end differs from that, including null to clear it.
	const originalEnd = endOf(original);
	const shift = Date.parse(next.starts_at) - Date.parse(original.starts_at);
	const implied = originalEnd === null ? null : Date.parse(originalEnd) + shift;
	const wanted = next.ends_at === null ? null : Date.parse(next.ends_at);
	if (wanted !== implied) patch.ends_at = next.ends_at;
	return patch;
}
