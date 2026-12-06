import type { Schemas } from './api/client.js';

type Rsvp = Schemas['Rsvp'];

/**
 * The caller's live RSVP. The contract says my_rsvp is null once left, but RsvpStatus includes
 * 'left' and the backend currently returns the left row (reported); treating it as "no RSVP"
 * works with either.
 */
export function activeRsvp(rsvp: Rsvp | null): Rsvp | null {
	return rsvp !== null && rsvp.status !== 'left' ? rsvp : null;
}
