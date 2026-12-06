/** SPEC §4 Password: NIST SP 800-63B §3.1.1.2, 8–128 characters, no composition rules. */
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;

/** Only length is checked client-side; the common-password list is the server's job (422). */
export function passwordLengthOk(password: string): boolean {
	// Count code points, not UTF-16 units, as NIST counts characters.
	const n = [...password].length;
	return n >= PASSWORD_MIN && n <= PASSWORD_MAX;
}
