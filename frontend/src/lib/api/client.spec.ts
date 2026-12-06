import { describe, expect, it } from 'vitest';
import { ApiError, isProblem, section, unwrap, withJsonContentType } from './client';

const problem = {
	type: 'about:blank',
	title: 'Unauthenticated',
	status: 401,
	code: 'unauthenticated'
};

describe('unwrap', () => {
	it('returns data on success', async () => {
		const call = Promise.resolve({ data: 1, response: new Response(null, { status: 200 }) });
		await expect(unwrap(call)).resolves.toBe(1);
	});

	it('throws ApiError carrying the problem body', async () => {
		const call = Promise.resolve({ error: problem, response: new Response(null, { status: 401 }) });
		await expect(unwrap(call)).rejects.toMatchObject({
			status: 401,
			problem: { code: 'unauthenticated' }
		});
	});

	it('throws with a null problem for non-problem bodies', async () => {
		const call = Promise.resolve({
			error: 'bad gateway',
			response: new Response(null, { status: 502 })
		});
		const err: unknown = await unwrap(call).catch((e: unknown) => e);
		expect(err).toBeInstanceOf(ApiError);
		expect((err as ApiError).problem).toBeNull();
	});
});

describe('isProblem', () => {
	it('requires status, code and title', () => {
		expect(isProblem(problem)).toBe(true);
		expect(isProblem({ status: 500 })).toBe(false);
		expect(isProblem(null)).toBe(false);
	});
});

describe('unwrap Retry-After', () => {
	it('reads delta-seconds and ignores HTTP dates', async () => {
		const mk = (h: string) =>
			unwrap(
				Promise.resolve({
					error: problem,
					response: new Response(null, { status: 429, headers: { 'Retry-After': h } })
				})
			).then(
				() => {
					throw new Error('expected a rejection');
				},
				(e: unknown) => e as ApiError
			);
		expect((await mk('120')).retryAfter).toBe(120);
		expect((await mk('Wed, 21 Oct 2026 07:28:00 GMT')).retryAfter).toBeNull();
	});
});

describe('section', () => {
	it('wraps success', async () => {
		await expect(section(Promise.resolve(5))).resolves.toEqual({ ok: true, data: 5 });
	});

	it('degrades on non-401 API errors (e.g. 501 not yet implemented)', async () => {
		await expect(section(Promise.reject(new ApiError(501, null)))).resolves.toEqual({ ok: false });
	});

	it('rethrows 401 so the page can redirect to login', async () => {
		await expect(section(Promise.reject(new ApiError(401, null)))).rejects.toBeInstanceOf(ApiError);
	});

	it('rethrows non-API errors', async () => {
		await expect(section(Promise.reject(new TypeError('x')))).rejects.toBeInstanceOf(TypeError);
	});
});

describe('withJsonContentType', () => {
	const url = 'http://localhost/api/events/e1/rsvp';
	it('adds JSON content type to bodiless mutations', () => {
		const r = withJsonContentType(new Request(url, { method: 'DELETE' }));
		expect(r.headers.get('Content-Type')).toBe('application/json');
		expect(r.method).toBe('DELETE');
	});
	it('leaves safe methods and explicit content types alone', () => {
		expect(withJsonContentType(new Request(url)).headers.has('Content-Type')).toBe(false);
		const typed = new Request(url, { method: 'POST', headers: { 'Content-Type': 'text/plain' } });
		expect(withJsonContentType(typed).headers.get('Content-Type')).toBe('text/plain');
	});
});
