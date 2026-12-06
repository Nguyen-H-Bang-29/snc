import { describe, expect, it } from 'vitest';
import { loginUrl, safeNext } from './auth';

describe('safeNext', () => {
	it('keeps same-origin paths', () => {
		expect(safeNext('/tree')).toBe('/tree');
		expect(safeNext('/me?x=1')).toBe('/me?x=1');
	});

	it.each([null, '', 'https://evil.com', '//evil.com', '/\\evil.com', 'javascript:alert(1)'])(
		'falls back to / for %s',
		(raw) => {
			expect(safeNext(raw)).toBe('/');
		}
	);
});

describe('loginUrl', () => {
	it('carries the current path as next, except for home', () => {
		expect(loginUrl(new URL('http://x/tree?a=1'))).toBe('/login?next=%2Ftree%3Fa%3D1');
		expect(loginUrl(new URL('http://x/'))).toBe('/login');
	});
});
