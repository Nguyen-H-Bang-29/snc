import { api, section, unwrap } from '#lib/api/client.js';
import { requireMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url }) => {
	const [me, invites] = await Promise.all([
		requireMe(fetch, url),
		section(unwrap(api.GET('/invites', { fetch })))
	]);
	return { me, invites };
};
