import { passwordLengthOk } from './password.js';

/**
 * What the single "password or code" field holds. The contract keeps the two disjoint: an OTP is
 * exactly 6 digits (OtpVerify.code `^[0-9]{6}$`), and every password is 8–128 characters
 * (PasswordText, used by signup, set and reset). So the shape decides the endpoint.
 *
 * - `code`: 6 digits → POST /auth/otp/verify
 * - `password`: anything that could be a password → /auth/password/login or /signup
 * - `incomplete`: empty, 1–5 digits (a code being typed), or a password under 8 characters:
 *   nothing to send yet (and nothing that could succeed, so no throttle budget is spent).
 */
export type SecretKind = 'code' | 'password' | 'incomplete';

export function secretKind(secret: string): SecretKind {
	if (/^\d{6}$/.test(secret)) return 'code';
	if (/^\d{0,5}$/.test(secret)) return 'incomplete';
	return passwordLengthOk(secret) ? 'password' : 'incomplete';
}
