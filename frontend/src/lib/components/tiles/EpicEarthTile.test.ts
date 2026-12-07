import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { widgetSummary } = vi.hoisted(() => ({ widgetSummary: vi.fn() }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import EpicEarthTile from './EpicEarthTile.svelte';

const props = { widgetId: 'epic_earth', refreshIntervalSeconds: 10800 };

function frame(n: number) {
	return {
		identifier: `id${n}`,
		time: `2026-12-03T0${n}:00:00Z`,
		caption: 'EPIC',
		lat: -12.4,
		lon: 177 - n * 15,
		image_url: `https://epic.gsfc.nasa.gov/archive/natural/2026/12/03/jpg/epic_${n}.jpg`,
	};
}

describe('EpicEarthTile', () => {
	it('shows the first frame of the day with its time and centre point', async () => {
		widgetSummary.mockResolvedValue({
			title: 'EPIC Earth',
			collection: 'natural',
			cycle_seconds: 8,
			date: '2026-12-03',
			images: [frame(0), frame(1)],
		});

		render(EpicEarthTile, { props });

		const img = await screen.findByAltText(/sunlit side of Earth/);
		expect(img).toHaveAttribute('src', frame(0).image_url);
		expect(screen.getByText('centered -12°, 177°')).toBeInTheDocument();
	});

	it('explains an upstream failure', async () => {
		widgetSummary.mockResolvedValue({
			title: 'EPIC Earth',
			collection: 'natural',
			cycle_seconds: 8,
			date: null,
			images: [],
			error: "NASA's EPIC service returned HTTP 502",
			error_code: 'upstream_error',
		});

		render(EpicEarthTile, { props });

		expect(await screen.findByText("NASA's EPIC service returned HTTP 502")).toBeInTheDocument();
	});
});
