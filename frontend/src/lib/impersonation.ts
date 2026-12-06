import { ApiError, api, unwrap, type Schemas } from './api/client.js';
import { setMe } from './session.svelte.js';

export type EndResult =
	| { readonly kind: 'actor'; readonly me: Schemas['Me'] }
	/** 401: the actor's own session is gone too; both cookies were cleared. */
	| { readonly kind: 'signed_out' }
	/** 409: there was no impersonator cookie. */
	| { readonly kind: 'not_impersonating' };

/**
 * endImpersonation (SPEC §4). Needs only the impersonator cookie, so it also works after the
 * 1 h impersonation session lapsed. Updates the session store.
 */
export async function endImpersonation(): Promise<EndResult> {
	try {
		const me = await unwrap(api.POST('/auth/impersonation/end'));
		setMe(me);
		return { kind: 'actor', me };
	} catch (e: unknown) {
		if (e instanceof ApiError && e.status === 401) {
			setMe(null);
			return { kind: 'signed_out' };
		}
		if (e instanceof ApiError && e.code === 'not_impersonating')
			return { kind: 'not_impersonating' };
		throw e;
	}
}

/** impersonateUser (A10): returns the target's Me, with impersonated_by set. */
export async function startImpersonation(userId: string): Promise<Schemas['Me']> {
	const me = await unwrap(
		api.POST('/users/{id}/impersonate', { params: { path: { id: userId } } })
	);
	setMe(me);
	return me;
}
