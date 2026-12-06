import { api, unwrap, type Schemas } from '#lib/api/client.js';

type Bank = Schemas['Bank'];

/** Case- and diacritic-insensitive key ("Ngân hàng Đông Á" → "ngan hang dong a"). */
export function fold(s: string): string {
	return s
		.normalize('NFD')
		.replace(/\p{M}/gu, '')
		.replace(/đ/g, 'd')
		.replace(/Đ/g, 'D')
		.toLowerCase()
		.trim();
}

/**
 * G3: match short_name, code and name (plus BIN). Prefix matches on short_name/code rank first,
 * so "vcb" or "viet" put Vietcombank at the top.
 */
export function searchBanks(banks: readonly Bank[], query: string, limit = 8): Bank[] {
	const q = fold(query);
	if (q === '') return banks.slice(0, limit);
	const score = (b: Bank): number => {
		const short = fold(b.short_name);
		const code = fold(b.code);
		if (code === q || short === q) return 0;
		if (code.startsWith(q) || short.startsWith(q)) return 1;
		if (short.includes(q) || code.includes(q)) return 2;
		if (fold(b.name).includes(q) || b.bin.startsWith(q)) return 3;
		return -1;
	};
	return banks
		.map((b) => [score(b), b] as const)
		.filter(([s]) => s >= 0)
		.sort((a, b) => a[0] - b[0])
		.slice(0, limit)
		.map(([, b]) => b);
}

let cache: Promise<Bank[]> | null = null;

/** G3: the snapshot never changes within a session; a failure isn't cached so a retry can work. */
export function loadBanks(): Promise<Bank[]> {
	cache ??= unwrap(api.GET('/banks')).catch((e: unknown) => {
		cache = null;
		throw e;
	});
	return cache;
}
