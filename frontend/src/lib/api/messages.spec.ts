import { describe, expect, it } from 'vitest';
import { ApiError, type Problem } from './client';
import { errorMessage } from './messages';

const problem = (code: string, status: number): Problem =>
	({ type: 'about:blank', title: code, status, code }) as Problem;

describe('errorMessage', () => {
	it('maps known codes to Vietnamese copy', () => {
		expect(errorMessage(new ApiError(400, problem('otp_invalid', 400)))).toBe(
			'Mã không đúng hoặc đã hết hạn.'
		);
	});

	it('rounds Retry-After up to whole minutes', () => {
		expect(errorMessage(new ApiError(429, problem('rate_limited', 429), 61))).toBe(
			'Thử quá nhiều lần. Thử lại sau 2 phút.'
		);
	});

	it('treats non-API errors as network failures', () => {
		expect(errorMessage(new TypeError('Failed to fetch'))).toMatch(/Không kết nối được/);
	});

	it('falls back for codes newer than this build', () => {
		expect(errorMessage(new ApiError(409, problem('something_new', 409)))).toBe(
			'Có lỗi xảy ra. Thử lại sau.'
		);
	});
});
