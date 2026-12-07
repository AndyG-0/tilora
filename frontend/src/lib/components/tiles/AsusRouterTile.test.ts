import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { widgetSummary } = vi.hoisted(() => ({ widgetSummary: vi.fn() }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import AsusRouterTile from './AsusRouterTile.svelte';

describe('AsusRouterTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading…')).toBeInTheDocument();
	});

	it('shows a not-connected state', async () => {
		widgetSummary.mockResolvedValue({
			connected: false,
			wan_connected: false,
			client_count: 0,
			host: '',
			ssh_port: 22,
			username: '',
			has_password: false,
		});

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not connected')).toBeInTheDocument();
	});

	it('renders WAN status and client count when connected', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			wan_connected: true,
			client_count: 3,
			host: 'router.local',
			ssh_port: 22,
			username: 'admin',
			has_password: true,
		});

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('WAN up')).toBeInTheDocument();
		expect(screen.getByText('3 connected')).toBeInTheDocument();
	});

	it('shows WAN down and singular client count', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			wan_connected: false,
			client_count: 1,
			host: 'router.local',
			ssh_port: 22,
			username: 'admin',
			has_password: true,
		});

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('WAN down')).toBeInTheDocument();
		expect(screen.getByText('1 connected')).toBeInTheDocument();
	});

	it('shows an error line when the plugin surfaces a fetch error', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			wan_connected: false,
			client_count: 0,
			host: 'router.local',
			ssh_port: 22,
			username: 'admin',
			has_password: true,
			error: 'Could not reach the router',
		});

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Could not reach the router')).toBeInTheDocument();
	});

	it('renders the client breakdown, live rate, router health and info', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			wan_connected: true,
			client_count: 9,
			host: 'router.local',
			ssh_port: 22,
			username: 'admin',
			has_password: true,
			poll_interval_seconds: 60,
			wan_ip: '203.0.113.5',
			model: 'RT-AX88U',
			wired_count: 3,
			wireless_count: 6,
			bands: [
				{ band: '2.4GHz', count: 2 },
				{ band: '5GHz', count: 4 },
			],
			rx_rate_bps: 1_250_000,
			tx_rate_bps: 125_000,
			load_1m: 0.5,
			mem_percent: 61.4,
			uptime_seconds: 90_000,
			cpu_temp_celsius: 67.5,
			firmware: '3.0.0.4.388_24231',
		});

		render(AsusRouterTile, { props: { widgetId: 'asus_router', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('203.0.113.5')).toBeInTheDocument();
		expect(screen.getByText('Wired')).toBeInTheDocument();
		expect(screen.getByText('5GHz')).toBeInTheDocument();
		expect(screen.getByText('↓ 10.0 Mbps')).toBeInTheDocument();
		expect(screen.getByText('↑ 1.0 Mbps')).toBeInTheDocument();
		expect(screen.getByText('Load 0.50 · RAM 61% · 68°C')).toBeInTheDocument();
		expect(screen.getByText('RT-AX88U · 3.0.0.4.388_24231 · Up 1d 1h')).toBeInTheDocument();
	});
});
