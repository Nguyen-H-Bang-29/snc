import { describe, expect, it } from 'vitest';
import { descendantCount, isPeerPlaced } from './tree';

//      r
//    a   b
//   c d
//   e
const nodes = [
	{ id: 'r', parent_id: null },
	{ id: 'a', parent_id: 'r' },
	{ id: 'c', parent_id: 'a' },
	{ id: 'e', parent_id: 'c' },
	{ id: 'd', parent_id: 'a' },
	{ id: 'b', parent_id: 'r' }
];

describe('descendantCount', () => {
	it('counts the whole branch below a node', () => {
		expect(descendantCount(nodes, 'r')).toBe(5);
		expect(descendantCount(nodes, 'a')).toBe(3);
		expect(descendantCount(nodes, 'e')).toBe(0);
	});

	it('is 0 for an unknown id', () => {
		expect(descendantCount(nodes, 'zz')).toBe(0);
	});
});

describe('isPeerPlaced', () => {
	it('is true only when the inviter is not the parent', () => {
		expect(isPeerPlaced({ parent_id: 'r', invited_by: { id: 'a' } })).toBe(true);
		expect(isPeerPlaced({ parent_id: 'a', invited_by: { id: 'a' } })).toBe(false);
		expect(isPeerPlaced({ parent_id: null, invited_by: null })).toBe(false);
	});
});
