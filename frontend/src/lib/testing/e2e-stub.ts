import type { Page, Request, Route } from '@playwright/test';

/** Test-only: a tiny in-page fake of the API for Playwright (never imported by the app). */
export type Handler = (req: Request) => { status?: number; json?: unknown } | undefined;

export const problem = (status: number, code: string) => ({
	status,
	contentType: 'application/problem+json',
	body: JSON.stringify({ type: 'about:blank', title: code, status, code })
});

export const me = (over: Record<string, unknown> = {}) => ({
	id: 'u2',
	display_name: 'Minh',
	email: 'm@example.com',
	email_verified: true,
	has_password: false,
	is_root: false,
	can_invite: true,
	bank: null,
	has_pay_qr: false,
	created_at: '2026-12-01T00:00:00Z',
	impersonated_by: null,
	...over
});

/** Mirrors the backend CSRF guard (SPEC §6): mutations without JSON content type get 415. */
export function csrfRejected(req: Request): boolean {
	if (['GET', 'HEAD', 'OPTIONS'].includes(req.method())) return false;
	const type = (req.headers()['content-type'] ?? '').split(';')[0].trim().toLowerCase();
	return type !== 'application/json';
}

export interface Call {
	method: string;
	path: string;
	body: unknown;
}

/**
 * Routes /api/** through `handler` (keyed by "METHOD /path"); unknown routes get 501 like the
 * backend's scaffolding. Returns the list of calls made, for assertions.
 */
export async function stubApi(page: Page, handler: Handler): Promise<Call[]> {
	const calls: Call[] = [];
	await page.route('**/api/**', async (route: Route) => {
		const req = route.request();
		const path = new URL(req.url()).pathname;
		calls.push({
			method: req.method(),
			path,
			body: req.postData() ? (req.postDataJSON() as unknown) : null
		});
		if (csrfRejected(req)) return route.fulfill(problem(415, 'unsupported_media_type'));
		const res = handler(req);
		if (res === undefined && key(req) === 'POST /api/auth/impersonation/end')
			return route.fulfill(problem(409, 'not_impersonating')); // the backend's answer without the cookie
		if (res === undefined) return route.fulfill(problem(501, 'not_implemented'));
		if (res.json === undefined) return route.fulfill({ status: res.status ?? 204 });
		return route.fulfill({ status: res.status ?? 200, json: res.json });
	});
	return calls;
}

export const key = (req: Request): string => `${req.method()} ${new URL(req.url()).pathname}`;
