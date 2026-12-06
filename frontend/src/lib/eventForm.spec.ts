import { describe, expect, it } from 'vitest';
import type { Schemas } from './api/client';
import {
	draftFromEvent,
	draftToFields,
	draftValid,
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
