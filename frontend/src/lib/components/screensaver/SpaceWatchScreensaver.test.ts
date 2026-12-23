import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';

import SpaceWatchScreensaver from './SpaceWatchScreensaver.svelte';

function asteroid(id: string, name: string, miss_lunar: number, hazardous = false) {
	return {
		id,
		name,
		close_approach_at: '2026-12-08T12:00:00Z',
		miss_lunar,
		miss_km: null,
		velocity_kps: null,
		diameter_m_min: 10,
		diameter_m_max: 20,
		hazardous,
		jpl_url: null,
	};
}

const baseData = {
	title: 'Space Watch',
	configured: true,
	asteroids: [asteroid('1', '(2026 AB)', 2.1, true), asteroid('2', '(2026 CD)', 12.4)],
	asteroid_count: 2,
	hazardous_count: 1,
	space_weather: {
		days: 7,
		flare_count: 1,
		strongest_flare: { class_type: 'M1.2', begin_at: null, peak_at: null, source_location: null, link: null },
		latest_flare: null,
		cme_count: 3,
		storm_count: 0,
		max_kp: 3,
		g_scale: null,
		quiet: true,
	},
	flares: [],
	cmes: [],
	storms: [],
	notifications: [],
};

describe('SpaceWatchScreensaver', () => {
	it('renders the radar, asteroid list and space weather', () => {
		const { container, getByText } = render(SpaceWatchScreensaver, { props: { data: baseData } });

		expect(container.querySelector('.radar svg')).toBeTruthy();
		expect(container.querySelectorAll('.rock')).toHaveLength(2);
		expect(getByText('(2026 AB)')).toBeTruthy();
		expect(getByText('2.1 LD')).toBeTruthy();
		expect(container.querySelector('.rock .marker.hazardous')).toBeTruthy();
		expect(getByText('M1.2')).toBeTruthy();
	});

	it('shows a note and no radar when there are no asteroids', () => {
		const { container } = render(SpaceWatchScreensaver, {
			props: { data: { ...baseData, asteroids: [], asteroid_count: 0, hazardous_count: 0 } },
		});

		expect(container.querySelector('.radar')).toBeNull();
		expect(container.querySelectorAll('.rock')).toHaveLength(0);
		expect(container.querySelector('.list .note')).toBeTruthy();
	});

	it('highlights the row of the asteroid picked on the radar, and the reverse', async () => {
		const { container } = render(SpaceWatchScreensaver, { props: { data: baseData } });
		const dots = container.querySelectorAll<SVGCircleElement>('.radar circle.dot[role="button"]');
		expect(dots).toHaveLength(2);

		const dot = [...dots].find((d) => d.getAttribute('aria-label')?.startsWith('(2026 CD)'))!;
		await fireEvent.click(dot);
		const selected = container.querySelectorAll('.rock.selected');
		expect(selected).toHaveLength(1);
		expect(selected[0].textContent).toContain('(2026 CD)');

		const firstRow = container.querySelectorAll<HTMLElement>('.rock')[0];
		await fireEvent.click(firstRow);
		expect(container.querySelector('.rock.selected')?.textContent).toContain('(2026 AB)');
		expect(container.querySelector('circle.dot.selected')?.getAttribute('aria-label')).toMatch(/^\(2026 AB\)/);
	});

	it('adds a picked asteroid beyond the listed rows as an extra row', async () => {
		const many = Array.from({ length: 8 }, (_, i) => asteroid(String(i), `Rock ${i}`, 10 + i));
		const { container } = render(SpaceWatchScreensaver, {
			props: { data: { ...baseData, asteroids: many, asteroid_count: 8, hazardous_count: 0 } },
		});
		expect(container.querySelectorAll('.rock')).toHaveLength(6);

		const dot = [...container.querySelectorAll('circle.dot')].find((d) =>
			d.getAttribute('aria-label')?.startsWith('Rock 7'),
		)!;
		await fireEvent.click(dot);
		const rows = container.querySelectorAll('.rock');
		expect(rows).toHaveLength(7);
		expect(rows[6].classList.contains('selected')).toBe(true);
	});

	it('marks the radar dots and rows as screensaver controls', () => {
		const { container } = render(SpaceWatchScreensaver, { props: { data: baseData } });
		expect(container.querySelectorAll('circle.dot[data-screensaver-control]')).toHaveLength(2);
		expect(container.querySelectorAll('.rock[data-screensaver-control]')).toHaveLength(2);
	});
});
