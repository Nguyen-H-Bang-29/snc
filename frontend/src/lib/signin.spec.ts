import { describe, expect, it } from 'vitest';
import { secretKind } from './signin';

describe('secretKind', () => {
	it('treats exactly six digits as an OTP', () => {
		expect(secretKind('012345')).toBe('code');
	});

	it('waits while a code or a password is still too short', () => {
		expect(secretKind('')).toBe('incomplete');
		expect(secretKind('12345')).toBe('incomplete');
		expect(secretKind('abc1234')).toBe('incomplete');
	});

	it('treats anything that can be a password as one, including long digit strings', () => {
		expect(secretKind('hunter2hunter2')).toBe('password');
		expect(secretKind('12345678')).toBe('password');
		expect(secretKind('1234567')).toBe('incomplete');
	});
});
