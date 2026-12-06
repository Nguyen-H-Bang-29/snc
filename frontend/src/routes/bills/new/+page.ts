import { api, unwrap } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

/** C1, plus B10 prefill with ?event=<id>. */
export const load: PageLoad = async ({ fetch, url }) => {
	const eventId = url.searchParams.get('event');
	try {
		const [me, users, event] = await Promise.all([
			fetchMe(fetch),
			unwrap(api.GET('/users', { fetch })),
			eventId === null
				? Promise.resolve(null)
				: unwrap(api.GET('/events/{id}', { params: { path: { id: eventId } }, fetch }))
		]);
		return { me, users, event };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
