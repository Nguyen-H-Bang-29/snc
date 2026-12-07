import { describe, expect, it } from 'vitest';
import type { Schemas } from './api/client';
import {
	createFields,
	draftFromEvent,
	draftToFields,
	draftValid,
	endToIso,
	endsNextDay,
	eventPatch,
	localToIso,
	parseCapacity
} from './eventForm';

const event: Schemas['Event'] = {
	id: 'e1',
	host: { id: 'u1', display_name: 'Lan', active: true },
	title: 'Cầu lông tối T7',
	activity: 'Cầu lông',
	starts_at: '2026-12-12T12:00:00Z', // 19:00 local
	ends_at: null,
	location: 'Sân Tao Đàn',
	capacity: 12,
	series_id: null,
	going_units: 0,
	waitlist_count: 0,
	cancelled_at: null,
	my_rsvp: null,
	notes: '',
	created_at: '2026-12-01T00:00:00Z',
	updated_at: '2026-12-01T00:00:00Z',
	roster: []
};

describe('localToIso', () => {
	it('pins the +07:00 offset', () => {
		expect(localToIso('2026-12-12', '19:00')).toBe('2026-12-12T19:00:00+07:00');
		expect(Date.parse(localToIso('2026-12-13', '00:30'))).toBe(Date.parse('2026-12-12T17:30:00Z'));
	});

	it('rejects malformed input', () => {
		expect(() => localToIso('12/12/2026', '19:00')).toThrow(RangeError);
	});
});

describe('parseCapacity', () => {
	it('maps blank to unlimited and rejects out-of-range values', () => {
		expect(parseCapacity(' ')).toBeNull();
		expect(parseCapacity('12')).toBe(12);
		expect(parseCapacity('0')).toBeUndefined();
		expect(parseCapacity('1001')).toBeUndefined();
		expect(parseCapacity('2.5')).toBeUndefined();
	});
});

describe('draft round trip', () => {
	it('reads an event in local time and writes it back unchanged', () => {
		const d = draftFromEvent(event);
		expect(d).toMatchObject({ date: '2026-12-12', time: '19:00', capacity: '12' });
		expect(draftValid(d)).toBe(true);
		expect(Date.parse(draftToFields(d).starts_at)).toBe(Date.parse(event.starts_at));
	});
});

describe('eventPatch', () => {
	it('is empty when nothing changed', () => {
		expect(eventPatch(event, draftFromEvent(event))).toEqual({});
	});

	it('sends only changed fields, trimmed, with capacity cleared to null', () => {
		const d = { ...draftFromEvent(event), location: '  Sân Phú Thọ ', capacity: '', time: '19:30' };
		expect(eventPatch(event, d)).toEqual({
			location: 'Sân Phú Thọ',
			capacity: null,
			starts_at: '2026-12-12T19:30:00+07:00'
		});
	});
});

describe('end time (SPEC v0.22 §4 End time)', () => {
	const withEnd = { ...event, ends_at: '2026-12-12T14:00:00Z' }; // 19:00–21:00 local

	it('an end after the start time is the same day; at or before it, the next day', () => {
		expect(endToIso('2026-12-12', '19:00', '21:00')).toBe('2026-12-12T21:00:00+07:00');
		expect(endToIso('2026-12-12', '22:00', '00:30')).toBe('2026-12-13T00:30:00+07:00');
		expect(endToIso('2026-12-31', '19:00', '19:00')).toBe('2027-01-01T19:00:00+07:00'); // 24 h
		expect(endsNextDay('22:00', '00:30')).toBe(true);
		expect(endsNextDay('19:00', '21:00')).toBe(false);
		expect(endsNextDay('19:00', '')).toBe(false);
	});

	it('reads the end as a local time of day, blank when there is none or the field is absent', () => {
		expect(draftFromEvent(withEnd).endTime).toBe('21:00');
		expect(draftFromEvent(event).endTime).toBe('');
		const older: Partial<Schemas['Event']> = { ...event }; // a server before 0.22
		delete older.ends_at;
		expect(draftFromEvent(older as Schemas['Event']).endTime).toBe('');
	});

	it('create: ends_at only when set', () => {
		const d = draftFromEvent(event);
		expect(createFields(d)).not.toHaveProperty('ends_at');
		expect(createFields({ ...d, endTime: '21:00' }).ends_at).toBe('2026-12-12T21:00:00+07:00');
	});

	it('rejects a malformed end', () => {
		expect(draftValid({ ...draftFromEvent(event), endTime: '9pm' })).toBe(false);
	});

	it('patch: set, change and clear the end', () => {
		expect(eventPatch(event, { ...draftFromEvent(event), endTime: '21:00' })).toEqual({
			ends_at: '2026-12-12T21:00:00+07:00'
		});
		expect(eventPatch(withEnd, draftFromEvent(withEnd))).toEqual({});
		expect(eventPatch(withEnd, { ...draftFromEvent(withEnd), endTime: '21:30' })).toEqual({
			ends_at: '2026-12-12T21:30:00+07:00'
		});
		expect(eventPatch(withEnd, { ...draftFromEvent(withEnd), endTime: '' })).toEqual({
			ends_at: null
		});
	});

	it('patch: a moved day keeps the duration by saying nothing about the end', () => {
		// The server shifts the end with the start when ends_at is omitted.
		expect(eventPatch(withEnd, { ...draftFromEvent(withEnd), date: '2026-12-13' })).toEqual({
			starts_at: '2026-12-13T19:00:00+07:00'
		});
	});

	it('patch: a moved start time with the end left as shown sends that end', () => {
		// The form still says 21:00, so the event must end at 21:00, not 21:30.
		expect(eventPatch(withEnd, { ...draftFromEvent(withEnd), time: '19:30' })).toEqual({
			starts_at: '2026-12-12T19:30:00+07:00',
			ends_at: '2026-12-12T21:00:00+07:00'
		});
	});
});
