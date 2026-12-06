import { error, redirect } from '@sveltejs/kit';
import { ApiError, api, unwrap, type Schemas } from './api/client.js';
import { endImpersonation } from './impersonation.js';
import { setMe } from './session.svelte.js';

/**
 * Only same-origin paths: "/x" is allowed; "//evil.com" and "/\\evil.com" (protocol-relative, which
 * browsers resolve off-site) and absolute URLs are not. Prevents an open redirect via ?next=.
 */
export function safeNext(raw: string | null): string {
	if (raw === null || !raw.startsWith('/') || raw.startsWith('//') || raw.startsWith('/\\'))
		return '/';
	return raw;
}

export function loginUrl(from: URL): string {
	const next = from.pathname + from.search;
	return next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`;
}

/**
 * Turns an API failure inside a load function into SvelteKit's redirect or error page.
 *
 * On 401 it first tries to end an impersonation: a lapsed 1 h impersonation session (SPEC §4) also
 * shows up as 401, and the impersonator cookie is httpOnly, so asking is the only way to know.
 * If that restores the manager's own session, the same page reloads as them; otherwise /login.
 */
export async function failLoad(e: unknown, url: URL): Promise<never> {
	if (e instanceof ApiError) {
		if (e.status === 401) {
			const ended = await endImpersonation().catch(() => null);
			if (ended?.kind === 'actor') redirect(303, url.pathname + url.search);
			setMe(null);
			redirect(303, loginUrl(url));
		}
		error(e.status, e.problem?.title ?? 'Lỗi máy chủ');
	}
	throw e;
}

/** GET /me, remembered for the layout (impersonation banner). Throws ApiError like unwrap. */
export async function fetchMe(fetch: typeof globalThis.fetch): Promise<Schemas['Me']> {
	const me = await unwrap(api.GET('/me', { fetch }));
	setMe(me);
	return me;
}

/** The signed-in user, or a redirect to /login?next=<this page>. */
export async function requireMe(fetch: typeof globalThis.fetch, url: URL): Promise<Schemas['Me']> {
	try {
		return await fetchMe(fetch);
	} catch (e: unknown) {
		return failLoad(e, url);
	}
}
