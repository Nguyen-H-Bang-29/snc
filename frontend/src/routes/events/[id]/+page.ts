import { api, unwrap } from '#lib/api/client.js';
import { failLoad } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params, url }) => {
	try {
		const path = { params: { path: { id: params.id } }, fetch };
		const [me, event] = await Promise.all([
			unwrap(api.GET('/me', { fetch })),
			unwrap(api.GET('/events/{id}', path))
		]);
		return { meId: me.id, event };
	} catch (e: unknown) {
		failLoad(e, url);
	}
};
