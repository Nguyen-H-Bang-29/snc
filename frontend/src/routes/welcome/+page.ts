import { requireMe } from '#lib/auth.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url }) => ({ me: await requireMe(fetch, url) });
