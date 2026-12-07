import { describe, expect, it } from 'vitest';
import { RECENT_EVENT_MAX, groupByDay, recentEvents, spotsLabel, withoutCancelled } from './events';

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

describe('withoutCancelled', () => {
	it('drops cancelled events and keeps the order of the rest', () => {
		const got = withoutCancelled([
			{ id: 'a', cancelled_at: null },
			{ id: 'b', cancelled_at: '2026-12-06T01:00:00Z' },
			{ id: 'c', cancelled_at: null }
		]);
		expect(got.map((e) => e.id)).toEqual(['a', 'c']);
	});
});

describe('recentEvents', () => {
	const now = new Date('2026-12-06T14:00:00Z');
	const ev = (id: string, starts_at: string, cancelled_at: string | null = null) => ({
		id,
		starts_at,
		cancelled_at
	});
	it('keeps uncancelled events started in the last 24 h, newest first, once each', () => {
		const got = recentEvents(
			[
				ev('tonight', '2026-12-06T12:00:00Z'),
				ev('later', '2026-12-06T15:00:00Z'), // not started
				ev('yesterday', '2026-12-05T14:30:00Z'),
				ev('too-old', '2026-12-05T13:00:00Z'),
				ev('cancelled', '2026-12-06T11:00:00Z', '2026-12-06T01:00:00Z'),
				ev('tonight', '2026-12-06T12:00:00Z') // in both scopes
			],
			now
		);
		expect(got.map((e) => e.id)).toEqual(['tonight', 'yesterday']);
	});
	it('shows at most a few', () => {
		const many = Array.from({ length: 6 }, (_, i) =>
			ev(`e${String(i)}`, new Date(now.getTime() - (i + 1) * 3_600_000).toISOString())
		);
		expect(recentEvents(many, now).map((e) => e.id)).toEqual(['e0', 'e1', 'e2']);
		expect(RECENT_EVENT_MAX).toBe(3);
	});
});
