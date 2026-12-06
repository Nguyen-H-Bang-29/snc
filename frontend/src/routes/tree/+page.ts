import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url }) => {
	try {
		const [me, nodes] = await Promise.all([fetchMe(fetch), unwrap(api.GET('/tree', { fetch }))]);
		return { meId: me.id, nodes };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
