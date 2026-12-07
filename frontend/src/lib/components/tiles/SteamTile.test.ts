import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { goto, widgetSummary } = vi.hoisted(() => ({ goto: vi.fn(), widgetSummary: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import SteamTile from './SteamTile.svelte';

describe('SteamTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading…')).toBeInTheDocument();
	});

	it('shows a not-configured hint', async () => {
		widgetSummary.mockResolvedValue({
			configured: false,
			player: null,
			current_game: null,
			recent_games: [],
			news: [],
			steamid: '',
			has_api_key: false,
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not configured')).toBeInTheDocument();
	});

	it('shows an error message when the plugin surfaces a fetch error', async () => {
		widgetSummary.mockResolvedValue({
			configured: true,
			player: null,
			current_game: null,
			recent_games: [],
			news: [],
			steamid: '76561197960435530',
			has_api_key: true,
			error: 'Steam rejected the request — check the API key.',
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Steam rejected the request — check the API key.')).toBeInTheDocument();
	});

	it('renders the current game when playing, with recent games', async () => {
		widgetSummary.mockResolvedValue({
			configured: true,
			player: {
				steamid: '76561197960435530',
				name: 'Robin',
				avatar: 'https://example.com/avatar.jpg',
				status: 'Online',
				online: true,
				current_game: 'Half-Life 2',
			},
			current_game: 'Half-Life 2',
			recent_games: [
				{
					appid: 220,
					name: 'Half-Life 2',
					playtime_2weeks_minutes: 120,
					playtime_forever_minutes: 4500,
					icon_url: null,
				},
				{ appid: 400, name: 'Portal', playtime_2weeks_minutes: 0, playtime_forever_minutes: 300, icon_url: null },
				{ appid: 620, name: 'Portal 2', playtime_2weeks_minutes: 0, playtime_forever_minutes: 200, icon_url: null },
			],
			news: [],
			steamid: '76561197960435530',
			has_api_key: true,
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Robin')).toBeInTheDocument();
		expect(screen.getAllByText('Half-Life 2').length).toBeGreaterThan(0);
		expect(screen.getByText('Portal')).toBeInTheDocument();
		// the third recent game only shows on tall tiles
		expect(screen.getByText('Portal 2')).toHaveClass('tile-more-h');
	});

	it('shows the persona status when not currently playing anything', async () => {
		widgetSummary.mockResolvedValue({
			configured: true,
			player: {
				steamid: '76561197960435530',
				name: 'Robin',
				avatar: '',
				status: 'Away',
				online: true,
				current_game: null,
			},
			current_game: null,
			recent_games: [],
			news: [],
			steamid: '76561197960435530',
			has_api_key: true,
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Away')).toBeInTheDocument();
	});

	it('shows the latest news headline when news is present', async () => {
		widgetSummary.mockResolvedValue({
			configured: true,
			player: {
				steamid: '76561197960435530',
				name: 'Robin',
				avatar: '',
				status: 'Online',
				online: true,
				current_game: null,
			},
			current_game: null,
			recent_games: [],
			news: [
				{
					gid: '1',
					title: 'Half-Life 2 Update Released',
					url: 'https://example.com/news/1',
					author: 'Valve',
					contents: 'Fixed some bugs.',
					feedlabel: 'Updates',
					date: 1700000000,
					is_external_url: true,
					appid: 220,
					game_name: 'Half-Life 2',
				},
			],
			steamid: '76561197960435530',
			has_api_key: true,
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Latest: Half-Life 2 Update Released')).toBeInTheDocument();
	});

	it('shows no headline when there is no news', async () => {
		widgetSummary.mockResolvedValue({
			configured: true,
			player: {
				steamid: '76561197960435530',
				name: 'Robin',
				avatar: '',
				status: 'Online',
				online: true,
				current_game: null,
			},
			current_game: null,
			recent_games: [],
			news: [],
			steamid: '76561197960435530',
			has_api_key: true,
		});

		render(SteamTile, { props: { widgetId: 'steam', refreshIntervalSeconds: 60 } });

		await screen.findByText('Robin');
		expect(screen.queryByText(/^Latest:/)).not.toBeInTheDocument();
	});
});
