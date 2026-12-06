import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import { parseScope } from '#lib/eventScope.js';
import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params, url }) => {
	let loaded;
	try {
		const [me, event] = await Promise.all([
			fetchMe(fetch),
			unwrap(api.GET('/events/{id}', { params: { path: { id: params.id } }, fetch }))
		]);
		loaded = { me, event };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
	// Host only (B9); the server enforces it too (403), this just avoids a dead-end form.
	if (loaded.event.host.id !== loaded.me.id) error(403, 'Chỉ người tạo được sửa sự kiện.');
	if (loaded.event.cancelled_at !== null) error(409, 'Sự kiện đã bị huỷ.');
	// "following" only means something inside a series; elsewhere it equals "this" (SPEC §4 Series).
	const scope =
		loaded.event.series_id === null ? 'this' : parseScope(url.searchParams.get('scope'));
	return { event: loaded.event, scope };
};
