import { describe, expect, it } from 'vitest';
import { groupByDay, spotsLabel } from './events';

describe('groupByDay', () => {
	it('groups by local day and keeps input order', () => {
		const groups = groupByDay([
			{ id: 'a', starts_at: '2026-12-12T11:00:00Z' },
			{ id: 'b', starts_at: '2026-12-12T13:00:00Z' },
			{ id: 'c', starts_at: '2026-12-12T18:00:00Z' } // 01:00 on the 13th, UTC+7
		]);
		expect(groups.map((g) => [g.key, g.events.map((e) => e.id)])).toEqual([
			['2026-12-12', ['a', 'b']],
			['2026-12-13', ['c']]
		]);
	});
});

describe('spotsLabel', () => {
	it('shows capacity when set', () => {
		expect(spotsLabel(6, 12)).toBe('6/12');
		expect(spotsLabel(6, null)).toBe('6');
	});
});
