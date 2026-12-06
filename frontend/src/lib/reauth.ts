import type { Middleware } from 'openapi-fetch';
import { goto } from '$app/navigation';
import { loginUrl } from './auth.js';
import { endImpersonation } from './impersonation.js';
import { setMe } from './session.svelte.js';

const SAFE_METHODS: ReadonlySet<string> = new Set(['GET', 'HEAD', 'OPTIONS']);

/**
 * A mutation's 401 (the session ended while the page was open): the same recovery as a load's 401
 * (failLoad), done by navigating. A lapsed impersonation returns to the manager on this page;
 * otherwise /login?next=<this page>. Loads already handle their own 401s, so only mutations count.
 * /auth/* is skipped: sign-in failures are 400s, and endImpersonation's own 401 must not loop.
 */
export const reauthOnMutation: Middleware = {
	onResponse({ request, response }) {
		if (response.status !== 401 || SAFE_METHODS.has(request.method)) return;
		if (new URL(request.url).pathname.startsWith('/api/auth/')) return;
		void reauthenticate(new URL(location.href));
	}
};

async function reauthenticate(here: URL): Promise<void> {
	const ended = await endImpersonation().catch(() => null);
	if (ended?.kind === 'actor') {
		await goto(here.pathname + here.search, { invalidateAll: true, replaceState: true });
		return;
	}
	setMe(null);
	await goto(loginUrl(here), { replaceState: true });
}
