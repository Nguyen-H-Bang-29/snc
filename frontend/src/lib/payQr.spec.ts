import { describe, expect, it } from 'vitest';
import { checkPayQr, PAY_QR_MAX_BYTES } from './payQr';

function png(w: number, h: number): Uint8Array {
	const b = new Uint8Array(33);
	b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
	const v = new DataView(b.buffer);
	v.setUint32(16, w);
	v.setUint32(20, h);
	return b;
}

/** SOI, an APP0 segment, then SOF0 with height/width. */
function jpeg(w: number, h: number): Uint8Array {
	return new Uint8Array([
		0xff,
		0xd8,
		0xff,
		0xe0,
		0x00,
		0x04,
		0x00,
		0x00,
		0xff,
		0xc0,
		0x00,
		0x11,
		0x08,
		h >> 8,
		h & 0xff,
		w >> 8,
		w & 0xff,
		0x03,
		0,
		0,
		0
	]);
}

describe('checkPayQr', () => {
	it('accepts PNG and JPEG within limits, by magic bytes', () => {
		expect(checkPayQr(png(800, 800))).toEqual({ ok: true, type: 'image/png' });
		expect(checkPayQr(jpeg(1080, 1920))).toEqual({ ok: true, type: 'image/jpeg' });
	});
	it('rejects other types, oversize files and oversize dimensions', () => {
		expect(checkPayQr(new TextEncoder().encode('GIF89a......'))).toEqual({
			ok: false,
			reason: 'type'
		});
		expect(checkPayQr(new Uint8Array(PAY_QR_MAX_BYTES + 1))).toEqual({
			ok: false,
			reason: 'too_large'
		});
		expect(checkPayQr(png(5000, 10))).toEqual({ ok: false, reason: 'dimensions' });
		expect(checkPayQr(jpeg(10, 4097))).toEqual({ ok: false, reason: 'dimensions' });
	});
});
