import type { Schemas } from './api/client.js';

/**
 * The signed-in user as last seen by a load function. Client-only SPA (ssr = false), so module
 * state is per-tab, never shared between requests. Lets the root layout show the impersonation
 * banner (SPEC A10) on every screen without a /me request of its own.
 */
let current = $state<Schemas['Me'] | null>(null);

export const session = {
	get me(): Schemas['Me'] | null {
		return current;
	}
};

export function setMe(me: Schemas['Me'] | null): void {
	current = me;
}
