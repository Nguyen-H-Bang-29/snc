import { api, unwrap } from '#lib/api/client.js';
import { failLoad } from '#lib/auth.js';
import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params, url }) => {
	let loaded;
	try {
		const [me, event] = await Promise.all([
			unwrap(api.GET('/me', { fetch })),
			unwrap(api.GET('/events/{id}', { params: { path: { id: params.id } }, fetch }))
		]);
		loaded = { me, event };
	} catch (e: unknown) {
		failLoad(e, url);
	}
	// Host only (B9); the server enforces it too (403), this just avoids a dead-end form.
	if (loaded.event.host.id !== loaded.me.id) error(403, 'Chỉ người tạo được sửa sự kiện.');
	if (loaded.event.cancelled_at !== null) error(409, 'Sự kiện đã bị huỷ.');
	return { event: loaded.event };
};
