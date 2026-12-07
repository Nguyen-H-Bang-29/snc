import createClient from 'openapi-fetch';
import type { components, paths } from './schema';

export type Schemas = components['schemas'];
export type Problem = Schemas['Problem'];

/**
 * The fetch of calls made outside a load function. A named wrapper, so middleware can tell them from
 * a load's calls, which pass SvelteKit's `fetch` (reauth.ts).
 */
export const clientFetch: typeof globalThis.fetch = (input, init) => globalThis.fetch(input, init);

/** Same-origin API (SPEC §1 Hosting): the session cookie rides along; no CORS, no tokens in JS. */
export const api = createClient<paths>({ baseUrl: '/api', fetch: clientFetch });

const SAFE_METHODS: ReadonlySet<string> = new Set(['GET', 'HEAD', 'OPTIONS']);

/**
 * SPEC §6 CSRF defence: the server 415s any mutation without `Content-Type: application/json`,
 * including bodiless ones (leave, cancel, repeat, logout, revoke), which openapi-fetch would
 * otherwise send with no Content-Type at all.
 */
export function withJsonContentType(request: Request): Request {
	if (SAFE_METHODS.has(request.method) || request.headers.has('Content-Type')) return request;
	const headers = new Headers(request.headers);
	headers.set('Content-Type', 'application/json');
	return new Request(request, { headers });
}

api.use({ onRequest: ({ request }) => withJsonContentType(request) });

/** A non-2xx response, carrying the RFC 9457 problem body when the server sent one. */
export class ApiError extends Error {
	constructor(
		readonly status: number,
		readonly problem: Problem | null,
		/** Seconds, from `Retry-After` on 429/503. */
		readonly retryAfter: number | null = null
	) {
		super(problem?.title ?? `HTTP ${status}`);
		this.name = 'ApiError';
	}

	/** Problem code; a string because the server may send codes newer than this build's enum. */
	get code(): string | null {
		return this.problem?.code ?? null;
	}
}

export function isProblem(value: unknown): value is Problem {
	if (typeof value !== 'object' || value === null) return false;
	const v = value as Record<string, unknown>;
	return typeof v.status === 'number' && typeof v.code === 'string' && typeof v.title === 'string';
}

function retryAfterSeconds(response: Response): number | null {
	const raw = response.headers.get('Retry-After');
	if (raw === null || !/^\d+$/.test(raw.trim())) return null;
	return Number(raw);
}

interface FetchResult<T> {
	data?: T;
	error?: unknown;
	response: Response;
}

/** Resolves the success body or throws `ApiError`, so callers handle failures in one place. */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
	const { data, error, response } = await call;
	if (!response.ok || error !== undefined) {
		throw new ApiError(
			response.status,
			isProblem(error) ? error : null,
			retryAfterSeconds(response)
		);
	}
	return data as T;
}

export type Section<T> = { readonly ok: true; readonly data: T } | { readonly ok: false };

/**
 * For non-essential parts of a screen: any API failure except 401 degrades that section only
 * (e.g. an endpoint the backend hasn't shipped yet) instead of failing the whole page.
 */
export async function section<T>(call: Promise<T>): Promise<Section<T>> {
	try {
		return { ok: true, data: await call };
	} catch (e: unknown) {
		if (e instanceof ApiError && e.status !== 401) return { ok: false };
		throw e;
	}
}
