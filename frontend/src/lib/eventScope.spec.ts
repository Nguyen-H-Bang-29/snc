import { describe, expect, it } from 'vitest';
import { parseScope, scopeQuery } from './eventScope';

describe('parseScope', () => {
	it('accepts only "following", everything else is "this"', () => {
		expect(parseScope('following')).toBe('following');
		expect(parseScope('this')).toBe('this');
		expect(parseScope(null)).toBe('this');
		expect(parseScope('all')).toBe('this');
	});
});

describe('scopeQuery', () => {
	it('omits the server default', () => {
		expect(scopeQuery('this')).toEqual({});
		expect(scopeQuery('following')).toEqual({ scope: 'following' });
	});
});
