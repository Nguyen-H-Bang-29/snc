/** Helpers over GET /tree's flat, DFS-ordered node list (SPEC §4 invite tree). */

export interface TreeLink {
	readonly id: string;
	readonly parent_id: string | null;
}

/** Number of strict descendants: everyone a cut of this node also locks out. */
export function descendantCount(nodes: readonly TreeLink[], id: string): number {
	const children = new Map<string, string[]>();
	for (const n of nodes) {
		if (n.parent_id !== null)
			children.set(n.parent_id, [...(children.get(n.parent_id) ?? []), n.id]);
	}
	let count = 0;
	const stack = [...(children.get(id) ?? [])];
	for (let next = stack.pop(); next !== undefined; next = stack.pop()) {
		count++;
		stack.push(...(children.get(next) ?? []));
	}
	return count;
}

/** Peer placement: the inviter is not the tree parent (they share the parent instead). */
export function isPeerPlaced(node: {
	readonly parent_id: string | null;
	readonly invited_by: { readonly id: string } | null;
}): boolean {
	return node.invited_by !== null && node.invited_by.id !== node.parent_id;
}
