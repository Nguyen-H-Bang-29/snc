import { describe, expect, it } from 'vitest';
import { activeRsvp } from './rsvp';

const rsvp = (status: 'going' | 'waitlist' | 'left') => ({
	user: { id: 'u', display_name: 'U', active: true },
	guests: 0,
	units: 1,
	status,
	joined_at: '2026-12-01T00:00:00Z',
	left_at: status === 'left' ? '2026-12-02T00:00:00Z' : null
});

describe('activeRsvp', () => {
	it('keeps going and waitlist, drops left and null', () => {
		expect(activeRsvp(rsvp('going'))?.status).toBe('going');
		expect(activeRsvp(rsvp('waitlist'))?.status).toBe('waitlist');
		expect(activeRsvp(rsvp('left'))).toBeNull();
		expect(activeRsvp(null)).toBeNull();
	});
});
