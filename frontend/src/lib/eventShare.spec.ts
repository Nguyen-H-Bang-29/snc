import { describe, expect, it } from 'vitest';
import type { Schemas } from './api/client';
import { eventShareText, openSpots } from './eventShare';

const rsvp = (name: string, status: 'going' | 'waitlist', guests = 0): Schemas['Rsvp'] => ({
	user: { id: name, display_name: name, active: true },
	guests,
	units: 1 + guests,
	status,
	joined_at: '2026-12-01T00:00:00Z',
	left_at: null
});

const event = (over: Partial<Schemas['Event']> = {}): Schemas['Event'] => ({
	id: 'e1',
	host: { id: 'u1', display_name: 'Lan', active: true },
	title: 'Cầu lông tối T7',
	activity: 'Cầu lông',
	starts_at: '2026-12-12T12:00:00Z',
	ends_at: null,
	location: 'Sân Tao Đàn',
	capacity: 4,
	series_id: null,
	going_units: 3,
	waitlist_count: 1,
	cancelled_at: null,
	my_rsvp: null,
	notes: '',
	created_at: '2026-12-01T00:00:00Z',
	updated_at: '2026-12-01T00:00:00Z',
	roster: [rsvp('Lan', 'going', 1), rsvp('Minh', 'going'), rsvp('Huy', 'waitlist', 2)],
	...over
});

describe('eventShareText', () => {
	it('lists time, place, spots, roster, waitlist and the link', () => {
		expect(eventShareText(event(), 'https://snc.sarl/events/e1')).toBe(
			[
				'Cầu lông tối T7',
				'Thứ Bảy, 12/12 lúc 19:00',
				'Tại: Sân Tao Đàn',
				'Đã có: 3/4 · còn 1 chỗ',
				'',
				'1. Lan (+1)',
				'2. Minh',
				'Chờ: Huy (+2)',
				'',
				'Tham gia: https://snc.sarl/events/e1'
			].join('\n')
		);
	});

	it('shows the time as a range when the event has an end (B7)', () => {
		const text = eventShareText(event({ ends_at: '2026-12-12T14:00:00Z' }), 'u');
		expect(text.split('\n')[1]).toBe('Thứ Bảy, 12/12 lúc 19:00–21:00');
	});

	it('marks cancelled events and handles no capacity, no roster', () => {
		const text = eventShareText(
			event({ cancelled_at: '2026-12-02T00:00:00Z', capacity: null, going_units: 0, roster: [] }),
			'u'
		);
		expect(text.split('\n')[0]).toBe('[ĐÃ HUỶ] Cầu lông tối T7');
		expect(text).toContain('Đã có: 0 người');
		expect(text).not.toContain('Chờ:');
	});
});

describe('openSpots', () => {
	it('never goes negative after capacity is lowered', () => {
		expect(openSpots({ capacity: 2, going_units: 5 })).toBe(0);
		expect(openSpots({ capacity: null, going_units: 5 })).toBeNull();
	});
});
