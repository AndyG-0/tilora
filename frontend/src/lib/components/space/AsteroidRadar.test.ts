import { fireEvent, render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import type { Asteroid } from '#lib/api.js';
import AsteroidRadar, { DOT_MAX_R, DOT_MIN_R, dotRadius, radarRadius } from './AsteroidRadar.svelte';

function rock(id: string, lunar: number, extra: Partial<Asteroid> = {}): Asteroid {
	return {
		id,
		name: id,
		close_approach_at: `2026-12-0${id.length}T12:00:00Z`,
		miss_lunar: lunar,
		miss_km: lunar * 384_400,
		velocity_kps: 10,
		diameter_m_min: 20,
		diameter_m_max: 40,
		hazardous: false,
		jpl_url: null,
		...extra,
	};
}

describe('AsteroidRadar', () => {
	it('places distances on a log scale', () => {
		const step = radarRadius(1) - radarRadius(0.1);
		expect(radarRadius(10) - radarRadius(1)).toBeCloseTo(step);
		expect(radarRadius(100) - radarRadius(10)).toBeCloseTo(step);
		// Off-scale distances are pinned to the edges rather than drawn off the dial.
		expect(radarRadius(1000)).toBe(radarRadius(100));
		expect(radarRadius(0.001)).toBe(radarRadius(0.1));
	});

	it('draws bigger rocks as bigger dots, within bounds', () => {
		expect(dotRadius(500)).toBeGreaterThan(dotRadius(10));
		expect(dotRadius(10)).toBeCloseTo(1.5);
		expect(dotRadius(100)).toBeCloseTo(4);
		expect(dotRadius(1000)).toBeCloseTo(6.5);
		// A wide spread, but still clamped at both ends.
		expect(dotRadius(1e6)).toBe(DOT_MAX_R);
		expect(dotRadius(1)).toBe(DOT_MIN_R);
		expect(dotRadius(null)).toBe(2.5);
	});

	it('draws one dot per asteroid, coloured by risk', () => {
		const { container } = render(AsteroidRadar, {
			props: {
				asteroids: [rock('a', 30), rock('bb', 2.5), rock('ccc', 8, { hazardous: true })],
			},
		});

		expect(container.querySelectorAll('circle.dot')).toHaveLength(3);
		expect(container.querySelectorAll('circle.dot.hazardous')).toHaveLength(1);
		expect(container.querySelectorAll('circle.dot.close')).toHaveLength(1);
		expect(container.querySelectorAll('circle.dot.far')).toHaveLength(1);
		expect(screen.getByText('Moon')).toBeInTheDocument();
		expect(screen.getByText(/direction not shown/)).toBeInTheDocument();
	});

	it('shows a tapped asteroid in the caption', async () => {
		const { container } = render(AsteroidRadar, { props: { asteroids: [rock('2026 XY', 3.4)] } });

		await fireEvent.click(screen.getByRole('button', { name: /2026 XY/ }));

		expect(container.querySelector('figcaption')?.textContent).toMatch(/2026 XY · .* · 3\.4 LD · 20–40 m/);
	});

	it('shows a size key', () => {
		const { container } = render(AsteroidRadar, { props: { asteroids: [rock('a', 3)] } });
		const key = container.querySelector('.size-key');
		expect(key?.textContent).toMatch(/Size.*10 m.*100 m.*1 km/s);
		expect(key?.querySelectorAll('circle')).toHaveLength(3);
	});

	it('draws a preselected asteroid as selected, on top of the others', () => {
		const { container } = render(AsteroidRadar, {
			props: { asteroids: [rock('a', 3), rock('bb', 5), rock('ccc', 9)], selectedId: 'a' },
		});
		const dots = [...container.querySelectorAll('circle.dot')];
		expect(dots.at(-1)?.classList.contains('selected')).toBe(true);
		expect(dots.at(-1)?.getAttribute('aria-label')).toMatch(/^a ·/);
	});
});
