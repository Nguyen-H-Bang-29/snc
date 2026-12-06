import { error } from '@sveltejs/kit';
import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

/** C7: only while `editable` (creditor, not voided, no debtor share paid); the server 409s otherwise. */
export const load: PageLoad = async ({ fetch, url, params }) => {
	let loaded;
	try {
		const [me, users, bill] = await Promise.all([
			fetchMe(fetch),
			unwrap(api.GET('/users', { fetch })),
			unwrap(api.GET('/bills/{id}', { params: { path: { id: params.id } }, fetch }))
		]);
		loaded = { me, users, bill };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
	if (!loaded.bill.editable)
		error(409, 'Hoá đơn này không sửa được nữa (đã có người trả hoặc đã huỷ).');
	return loaded;
};
