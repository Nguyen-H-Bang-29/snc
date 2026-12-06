import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, params }) => {
	try {
		const [me, bill] = await Promise.all([
			fetchMe(fetch),
			unwrap(api.GET('/bills/{id}', { params: { path: { id: params.id } }, fetch }))
		]);
		return { meId: me.id, bill };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
