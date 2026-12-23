import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';

import SpaceWatchDetail from './SpaceWatchDetail.svelte';

function asteroid(id: string, name: string, miss_lunar: number) {
	return {
		id,
		name,
		close_approach_at: '2026-12-08T12:00:00Z',
		miss_lunar,
		miss_km: miss_lunar * 384_400,
		velocity_kps: 10,
		diameter_m_min: 10,
		diameter_m_max: 20,
		hazardous: false,
		jpl_url: `https://ssd.jpl.nasa.gov/?id=${id}`,
	};
}

const data = {
	title: 'Space Watch',
	configured: true,
	asteroids: [asteroid('1', '(2026 AB)', 2.1), asteroid('2', '(2026 CD)', 12.4)],
	asteroid_count: 2,
	hazardous_count: 0,
	space_weather: null,
	flares: [],
	cmes: [],
	storms: [],
	notifications: [],
};

function selectedRows(container: HTMLElement) {
	return [...container.querySelectorAll('tbody tr.selected')].map((r) => r.querySelector('td')?.textContent?.trim());
}

describe('SpaceWatchDetail', () => {
	it('highlights the table row of the asteroid picked on the radar', async () => {
		const { container } = render(SpaceWatchDetail, { props: { data } });
		const dot = [...container.querySelectorAll('circle.dot')].find((d) =>
			d.getAttribute('aria-label')?.startsWith('(2026 CD)'),
		)!;

		await fireEvent.click(dot);
		expect(selectedRows(container)).toEqual(['(2026 CD)']);

		await fireEvent.click(dot);
		expect(selectedRows(container)).toEqual([]);
	});

	it('picks the asteroid on the radar when its row is clicked, but not via the JPL link', async () => {
		const { container } = render(SpaceWatchDetail, { props: { data } });
		const rows = container.querySelectorAll<HTMLTableRowElement>('tbody tr');

		await fireEvent.click(rows[0].querySelectorAll('td')[1]);
		expect(selectedRows(container)).toEqual(['(2026 AB)']);
		expect(container.querySelector('circle.dot.selected')?.getAttribute('aria-label')).toMatch(/^\(2026 AB\)/);

		const link = rows[1].querySelector('a')!;
		link.addEventListener('click', (e) => e.preventDefault());
		await fireEvent.click(link);
		expect(selectedRows(container)).toEqual(['(2026 AB)']);
	});
});
