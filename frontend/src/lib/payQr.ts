/** SPEC §4 Static QR limits, pre-checked client-side (G2); the server still decides. */
export const PAY_QR_MAX_BYTES = 1024 * 1024;
export const PAY_QR_MAX_PX = 4096;

export type QrImageType = 'image/png' | 'image/jpeg';
export type QrCheck =
	| { readonly ok: true; readonly type: QrImageType }
	| { readonly ok: false; readonly reason: 'too_large' | 'type' | 'dimensions' };

const PNG_SIG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

/** Width/height from the header, like the server (no decode). null when not found. */
function pngSize(b: Uint8Array): [number, number] | null {
	if (b.length < 24) return null;
	const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
	return [v.getUint32(16), v.getUint32(20)]; // IHDR is always the first chunk
}

/** JPEG: walk the segments to the first SOFn (C0-CF except C4 DHT, C8 JPG, CC DAC). */
function jpegSize(b: Uint8Array): [number, number] | null {
	let i = 2;
	while (i + 9 < b.length) {
		if (b[i] !== 0xff) return null;
		const marker = b[i + 1];
		if (marker === 0xff) {
			i += 1; // fill byte
			continue;
		}
		const len = (b[i + 2] << 8) | b[i + 3];
		if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
			return [(b[i + 7] << 8) | b[i + 8], (b[i + 5] << 8) | b[i + 6]];
		}
		i += 2 + len;
	}
	return null;
}

/** Type by magic bytes, never by name (as the server); size and header dimensions. */
export function checkPayQr(b: Uint8Array): QrCheck {
	if (b.length > PAY_QR_MAX_BYTES) return { ok: false, reason: 'too_large' };
	const isPng = PNG_SIG.every((x, k) => b[k] === x);
	const isJpeg = b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff;
	if (!isPng && !isJpeg) return { ok: false, reason: 'type' };
	const size = isPng ? pngSize(b) : jpegSize(b);
	// An unreadable header is left to the server (it may still accept it); only a known excess fails.
	if (size !== null && (size[0] > PAY_QR_MAX_PX || size[1] > PAY_QR_MAX_PX)) {
		return { ok: false, reason: 'dimensions' };
	}
	return { ok: true, type: isPng ? 'image/png' : 'image/jpeg' };
}

export function qrCheckMessage(reason: 'too_large' | 'type' | 'dimensions'): string {
	switch (reason) {
		case 'too_large':
			return 'Ảnh quá lớn (tối đa 1 MB). Chụp màn hình mã QR thay vì ảnh gốc.';
		case 'type':
			return 'Chỉ nhận ảnh PNG hoặc JPEG.';
		case 'dimensions':
			return 'Ảnh quá lớn (tối đa 4096 × 4096 điểm ảnh).';
	}
}
