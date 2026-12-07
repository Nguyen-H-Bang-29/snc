import type { Middleware } from 'openapi-fetch';
import { goto } from '$app/navigation';
import { clientFetch } from './api/client.js';
import { loginUrl } from './auth.js';
import { endImpersonation } from './impersonation.js';
import { setMe } from './session.svelte.js';

/**
 * Any 401 outside a load function (the session ended while the page was open), whatever the method:
 * the same recovery as a load's 401 (failLoad), done by navigating. A lapsed impersonation returns
 * to the manager on this page; otherwise /login?next=<this page>.
 *
 * Skipped:
 * - a load's calls (they pass SvelteKit's fetch, not clientFetch): failLoad redirects them, and
 *   recovering twice would race on ending the impersonation;
 * - /auth/*: sign-in failures are 400s, sign-out treats 401 as done, and endImpersonation's own
 *   401 must not loop.
 */
export const reauthOn401: Middleware = {
	onResponse({ request, response, options }) {
		if (response.status !== 401 || options.fetch !== clientFetch) return;
		if (new URL(request.url).pathname.startsWith('/api/auth/')) return;
		void reauthenticate(new URL(location.href));
	}
};

let inFlight: Promise<void> | null = null;

/** One recovery at a time: a page may fire several calls that all come back 401. */
function reauthenticate(here: URL): Promise<void> {
	inFlight ??= recover(here).finally(() => (inFlight = null));
	return inFlight;
}

async function recover(here: URL): Promise<void> {
	const ended = await endImpersonation().catch(() => null);
	if (ended?.kind === 'actor') {
		await goto(here.pathname + here.search, { invalidateAll: true, replaceState: true });
		return;
	}
	setMe(null);
	await goto(loginUrl(here), { replaceState: true });
}
