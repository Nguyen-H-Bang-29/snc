import { api, section, unwrap } from '#lib/api/client.js';
import { requireMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url }) => {
	const [me, impersonations] = await Promise.all([
		requireMe(fetch, url),
		// Transparency list (A10); non-essential, degrades on its own.
		section(unwrap(api.GET('/me/impersonations', { fetch })))
	]);
	return { me, impersonations };
};
