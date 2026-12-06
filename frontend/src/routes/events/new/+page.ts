import { requireMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

// Auth check only: hosting needs nothing but an active session (SPEC §1).
export const load: PageLoad = async ({ fetch, url }) => ({ me: await requireMe(fetch, url) });
