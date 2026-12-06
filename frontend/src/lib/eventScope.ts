/** SPEC v0.14 §4 Series: which events an edit or cancel applies to. */
export type EditScope = 'this' | 'following';

/** From a URL param; anything but "following" is the safe default "this". */
export function parseScope(raw: string | null): EditScope {
	return raw === 'following' ? 'following' : 'this';
}

/** Query params for updateEvent / cancelEvent; "this" is the server default, so it is omitted. */
export function scopeQuery(scope: EditScope): { scope?: 'following' } {
	return scope === 'following' ? { scope } : {};
}
