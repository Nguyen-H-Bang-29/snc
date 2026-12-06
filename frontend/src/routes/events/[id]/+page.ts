import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params, url }) => {
	try {
		const path = { params: { path: { id: params.id } }, fetch };
		const [me, event] = await Promise.all([fetchMe(fetch), unwrap(api.GET('/events/{id}', path))]);
		return { meId: me.id, event };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
