import { api, section, unwrap } from '#lib/api/client.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params }) => ({
	token: params.token,
	// Public lookup (who invited you). Optional: the sign-up below works without it.
	invite: await section(
		unwrap(api.GET('/invites/lookup/{token}', { params: { path: { token: params.token } }, fetch }))
	)
});
