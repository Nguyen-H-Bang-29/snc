import { error, redirect } from '@sveltejs/kit';
import { ApiError, api, section, unwrap, type Schemas } from '#lib/api/client.js';
import type { PageLoad } from './$types';

type EventSummary = Schemas['EventSummary'];

/** A ~40-person circle has few upcoming events; cap the walk so a bug can't loop forever. */
const MAX_PAGES = 5;

async function upcomingEvents(fetch: typeof globalThis.fetch): Promise<EventSummary[]> {
	const items: EventSummary[] = [];
	let cursor: string | undefined;
	for (let i = 0; i < MAX_PAGES; i++) {
		const page = await unwrap(
			api.GET('/events', { params: { query: { scope: 'upcoming', limit: 100, cursor } }, fetch })
		);
		items.push(...page.items);
		if (page.next_cursor === null) break;
		cursor = page.next_cursor;
	}
	return items;
}

export const load: PageLoad = async ({ fetch }) => {
	try {
		// /me is essential (it is also the auth check); the rest degrade per section.
		const [me, balances, events] = await Promise.all([
			unwrap(api.GET('/me', { fetch })),
			section(unwrap(api.GET('/balances', { fetch }))),
			section(upcomingEvents(fetch))
		]);
		return { me, balances, events };
	} catch (e: unknown) {
		if (e instanceof ApiError) {
			if (e.status === 401) redirect(303, '/login');
			error(e.status, e.problem?.title ?? 'Lỗi máy chủ');
		}
		throw e;
	}
};
