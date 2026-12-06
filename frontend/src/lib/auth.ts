import { error, redirect } from '@sveltejs/kit';
import { ApiError, api, unwrap, type Schemas } from './api/client.js';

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

/** Turns an API failure inside a load function into SvelteKit's redirect (401) or error page. */
export function failLoad(e: unknown, url: URL): never {
	if (e instanceof ApiError) {
		if (e.status === 401) redirect(303, loginUrl(url));
		error(e.status, e.problem?.title ?? 'Lỗi máy chủ');
	}
	throw e;
}

/** The signed-in user, or a redirect to /login?next=<this page>. */
export async function requireMe(fetch: typeof globalThis.fetch, url: URL): Promise<Schemas['Me']> {
	try {
		return await unwrap(api.GET('/me', { fetch }));
	} catch (e: unknown) {
		failLoad(e, url);
	}
}
