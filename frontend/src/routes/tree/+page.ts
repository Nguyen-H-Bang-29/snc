import { api, unwrap } from '#lib/api/client.js';
import { failLoad } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url }) => {
	try {
		const [me, nodes] = await Promise.all([
			unwrap(api.GET('/me', { fetch })),
			unwrap(api.GET('/tree', { fetch }))
		]);
		return { meId: me.id, nodes };
	} catch (e: unknown) {
		failLoad(e, url);
	}
};
