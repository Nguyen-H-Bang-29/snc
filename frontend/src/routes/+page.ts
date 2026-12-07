import { api, section, unwrap, type Schemas } from '#lib/api/client.js';
import { failLoad, fetchMe } from '#lib/auth.js';
import { withoutCancelled } from '#lib/events.js';
import type { PageLoad } from './$types';

type EventSummary = Schemas['EventSummary'];

/** A ~40-person circle has few upcoming events; cap the walk so a bug can't loop forever. */
const MAX_PAGES = 5;
/** Newest past events: plenty for "Vừa diễn ra" (last 24 h, events.ts). */
const RECENT_PAST = 10;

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
	return withoutCancelled(items);
}

async function pastEvents(fetch: typeof globalThis.fetch): Promise<EventSummary[]> {
	const page = await unwrap(
		api.GET('/events', { params: { query: { scope: 'past', limit: RECENT_PAST } }, fetch })
	);
	return withoutCancelled(page.items);
}

export const load: PageLoad = async ({ fetch, url }) => {
	try {
		// /me is essential (it is also the auth check); the rest degrade per section.
		const [me, balances, events, past] = await Promise.all([
			fetchMe(fetch),
			section(unwrap(api.GET('/balances', { fetch }))),
			section(upcomingEvents(fetch)),
			section(pastEvents(fetch))
		]);
		return { me, balances, events, past };
	} catch (e: unknown) {
		return failLoad(e, url);
	}
};
