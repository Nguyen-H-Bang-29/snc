import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import { BILLS_PAGE } from '#lib/bills.js';
import type { PageLoad } from './$types';

/** C8: open bills by default; ?all=1 (the "show settled" box, kept in the URL) adds settled and voided. */
export const load: PageLoad = async ({ fetch, url }) => {
	const all = url.searchParams.get('all') === '1';
	try {
		const [me, page] = await Promise.all([
			fetchMe(fetch),
			unwrap(
				api.GET('/bills', { params: { query: { include_settled: all, limit: BILLS_PAGE } }, fetch })
			)
		]);
		return { me, all, bills: page.items, cursor: page.next_cursor };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
