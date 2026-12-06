import { ApiError, api, unwrap } from '#lib/api/client.js';
import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params }) => {
	try {
		const info = await unwrap(
			api.GET('/auth/password-reset/{token}', { params: { path: { token: params.token } }, fetch })
		);
		return { token: params.token, info };
	} catch (e: unknown) {
		// An unusable link is an expected state of this page, not an error page.
		if (e instanceof ApiError && e.code === 'reset_invalid')
			return { token: params.token, info: null };
		if (e instanceof ApiError) error(e.status, e.problem?.title ?? 'Lỗi máy chủ');
		throw e;
	}
};
