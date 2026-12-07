import { render, screen } from '@testing-library/svelte';
import { fireEvent } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const {
	widgetSummary,
	jellyfinImageUrl,
	jellyfinStreamUrl,
	jellyfinHlsMasterUrl,
	jellyfinStopPlayback,
	jellyfinItemDetail,
	jellyfinSubtitleUrl,
	updatePreferences,
	getPreferences,
} = vi.hoisted(() => ({
	widgetSummary: vi.fn(),
	jellyfinItemDetail: vi.fn().mockResolvedValue(null),
	jellyfinSubtitleUrl: vi.fn(),
	jellyfinImageUrl: vi.fn((widgetId: string, id: string) => `https://example.com/${widgetId}/${id}/image`),
	jellyfinStreamUrl: vi.fn((widgetId: string, id: string) => `https://example.com/${widgetId}/${id}/stream`),
	jellyfinHlsMasterUrl: vi.fn(
		(wId: string, itemId: string, opts: { playSessionId: string }) =>
			`https://example.com/${wId}/${itemId}/hls/master.m3u8?play_session_id=${opts.playSessionId}`,
	),
	jellyfinStopPlayback: vi.fn().mockResolvedValue({ status: 'ok' }),
	updatePreferences: vi.fn().mockResolvedValue({}),
	getPreferences: vi.fn().mockResolvedValue({}),
}));
vi.mock('#lib/api.js', () => ({
	api: {
		widgetSummary,
		jellyfinImageUrl,
		jellyfinStreamUrl,
		jellyfinHlsMasterUrl,
		jellyfinStopPlayback,
		jellyfinItemDetail,
		jellyfinSubtitleUrl,
		updatePreferences,
		getPreferences,
	},
}));

import JellyfinTile from './JellyfinTile.svelte';

describe('JellyfinTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading…')).toBeInTheDocument();
	});

	it('shows a not-connected state', async () => {
		widgetSummary.mockResolvedValue({ connected: false, sections: [] });

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not connected')).toBeInTheDocument();
	});

	it('shows an empty state when connected with no recent items', async () => {
		widgetSummary.mockResolvedValue({ connected: true, sections: [{ label: 'Recently added', items: [] }] });

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Nothing to show yet')).toBeInTheDocument();
	});

	it('explains why the library is empty when Jellyfin rejects the API key', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			sections: [{ label: 'Recently added', items: [] }],
			error: 'Jellyfin rejected the API key (HTTP 401)',
			error_code: 'auth',
		});

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Jellyfin rejected the API key (HTTP 401)')).toBeInTheDocument();
		expect(screen.queryByText('Nothing to show yet')).not.toBeInTheDocument();
	});

	it('shows a title card for items with no artwork instead of hiding them', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			sections: [
				{
					label: 'Recently added',
					items: [
						{ id: '1', name: 'Movie With Poster', has_poster: true },
						{ id: '2', name: 'Movie Without Poster', has_poster: false },
					],
				},
			],
		});

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(await screen.findByAltText('Movie With Poster')).toBeInTheDocument();
		expect(screen.queryByAltText('Movie Without Poster')).not.toBeInTheDocument();
		expect(screen.getByText('Movie Without Poster')).toBeInTheDocument();
	});

	it("uses an episode's series poster when the episode has no artwork", async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			sections: [
				{
					label: 'Recently added',
					items: [{ id: 'ep1', name: 'Week 13', has_poster: true, poster_item_id: 'series1' }],
				},
			],
		});

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		const img = await screen.findByAltText('Week 13');
		expect(img.getAttribute('src')).toBe('https://example.com/jellyfin/series1/image');
	});

	it('shows a section label only when more than one section has items', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			sections: [
				{ label: 'Recently added', items: [{ id: '1', name: 'Movie With Poster', has_poster: true }] },
				{ label: 'Continue watching', items: [{ id: '2', name: 'Half-watched', has_poster: true }] },
			],
		});

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Recently added')).toBeInTheDocument();
		expect(screen.getByText('Continue watching')).toBeInTheDocument();
	});

	it('opens the player when a poster is clicked, and closes it', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			sections: [{ label: 'Recently added', items: [{ id: '1', name: 'Movie With Poster', has_poster: true }] }],
		});

		render(JellyfinTile, { props: { widgetId: 'jellyfin', refreshIntervalSeconds: 60 } });
		const poster = await screen.findByRole('button', { name: 'Play Movie With Poster' });

		await fireEvent.click(poster);

		expect(screen.getByRole('dialog', { name: 'Movie With Poster' })).toBeInTheDocument();

		await fireEvent.click(screen.getByRole('button', { name: 'Close player' }));

		expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
	});
});
