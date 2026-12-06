import { describe, expect, it } from 'vitest';
import { passwordLengthOk } from './password';

describe('passwordLengthOk', () => {
	it('enforces 8–128 characters', () => {
		expect(passwordLengthOk('1234567')).toBe(false);
		expect(passwordLengthOk('12345678')).toBe(true);
		expect(passwordLengthOk('x'.repeat(128))).toBe(true);
		expect(passwordLengthOk('x'.repeat(129))).toBe(false);
	});

	it('counts emoji and Vietnamese as one character each', () => {
		expect(passwordLengthOk('😀😀😀😀😀😀😀😀')).toBe(true); // 8 code points, 16 UTF-16 units
		expect(passwordLengthOk('mậtkhẩu')).toBe(false); // 7 characters
	});
});
