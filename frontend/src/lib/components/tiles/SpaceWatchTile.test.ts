import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { widgetSummary } = vi.hoisted(() => ({ widgetSummary: vi.fn() }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import SpaceWatchTile from './SpaceWatchTile.svelte';

const props = { widgetId: 'space_watch', refreshIntervalSeconds: 1800 };

const weather = {
	days: 7,
	flare_count: 3,
	strongest_flare: { class_type: 'M1.4', begin_at: null, peak_at: null, source_location: null, link: null },
	latest_flare: null,
	cme_count: 2,
	storm_count: 1,
	max_kp: 6,
	g_scale: 'G2',
	quiet: false,
};

function rock(id: string, lunar: number, hazardous = false) {
	return {
		id,
		name: id,
		close_approach_at: '2026-12-06T12:00:00Z',
		miss_lunar: lunar,
		miss_km: null,
		velocity_kps: null,
		diameter_m_min: 10,
		diameter_m_max: 30,
		hazardous,
		jpl_url: null,
	};
}

describe('SpaceWatchTile', () => {
	it('shows the closest asteroids, a storm chip and the space weather strip', async () => {
		widgetSummary.mockResolvedValue({
			title: 'Space Watch',
			configured: true,
			asteroids: [rock('2026 AB', 1.7), rock('2026 CD', 4.2, true)],
			asteroid_count: 9,
			hazardous_count: 1,
			space_weather: weather,
		});

		render(SpaceWatchTile, { props });

		expect(await screen.findByText('2026 AB')).toBeInTheDocument();
		expect(screen.getByText('1.7 LD')).toBeInTheDocument();
		expect(screen.getByText(/9 this week/)).toBeInTheDocument();
		expect(screen.getByText('1 potentially hazardous')).toBeInTheDocument();
		expect(screen.getByText('G2 storm')).toBeInTheDocument();
		expect(screen.getByText('M1.4')).toBeInTheDocument();
		expect(screen.getByRole('img', { name: /2 asteroids/ })).toBeInTheDocument();
	});

	it('asks for a key when none is set', async () => {
		widgetSummary.mockResolvedValue({
			title: 'Space Watch',
			configured: false,
			asteroids: [],
			space_weather: null,
			error: 'Add a NASA API key in Settings to use Space Watch',
			error_code: 'misconfigured',
		});

		render(SpaceWatchTile, { props });

		expect(await screen.findByText('Add a NASA API key in Settings to use Space Watch')).toBeInTheDocument();
	});

	it('keeps showing space weather when the asteroid feed fails', async () => {
		widgetSummary.mockResolvedValue({
			title: 'Space Watch',
			configured: true,
			asteroids: [],
			asteroid_count: 0,
			space_weather: { ...weather, g_scale: null, max_kp: 3, quiet: true },
			asteroids_error: "NASA's asteroid feed returned HTTP 500",
		});

		render(SpaceWatchTile, { props });

		expect(await screen.findByText('Asteroid data unavailable')).toBeInTheDocument();
		expect(screen.getByText('Quiet')).toBeInTheDocument();
	});
});
