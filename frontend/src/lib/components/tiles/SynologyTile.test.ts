import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { widgetSummary } = vi.hoisted(() => ({ widgetSummary: vi.fn() }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import SynologyTile from './SynologyTile.svelte';

describe('SynologyTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading…')).toBeInTheDocument();
	});

	it('shows a not-connected state', async () => {
		widgetSummary.mockResolvedValue({
			connected: false,
			host: '',
			port: 5000,
			use_https: false,
			username: '',
			has_password: false,
			volumes: [],
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not connected')).toBeInTheDocument();
	});

	it('shows a no-volumes-found state when connected with no volumes', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			host: 'syno.local',
			port: 5000,
			use_https: false,
			username: 'admin',
			has_password: true,
			volumes: [],
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('No volumes found')).toBeInTheDocument();
	});

	it('renders the fetched volumes', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			host: 'syno.local',
			port: 5000,
			use_https: false,
			username: 'admin',
			has_password: true,
			volumes: [
				{ name: 'Volume 1', used_percent: 25.0, status: 'normal' },
				{ name: 'Volume 2', used_percent: 90.0, status: 'warning' },
			],
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Volume 1')).toBeInTheDocument();
		expect(screen.getByText('Volume 2')).toBeInTheDocument();
		expect(screen.getByText('25%')).toBeInTheDocument();
		expect(screen.getByText('90%')).toBeInTheDocument();
	});

	it('shows an error line when the plugin surfaces a fetch error', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			host: 'syno.local',
			port: 5000,
			use_https: false,
			username: 'admin',
			has_password: true,
			volumes: [],
			error: 'Could not reach the Synology NAS',
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Could not reach the Synology NAS')).toBeInTheDocument();
	});

	it('renders sizes, disk health, usage, network and system info when available', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			host: 'syno.local',
			port: 5000,
			use_https: false,
			username: 'admin',
			has_password: true,
			volumes: [
				{ name: 'Volume 1', used_percent: 50, status: 'normal', used_bytes: 2 * 1024 ** 4, total_bytes: 4 * 1024 ** 4 },
			],
			disk_count: 4,
			disks_ok: 3,
			max_disk_temp_celsius: 41,
			cpu_percent: 12.4,
			mem_percent: 61,
			net_rx_bps: 125000,
			net_tx_bps: 250000,
			model: 'DS920+',
			uptime: '12:34:56',
			temperature_celsius: 45,
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('2.0 TB / 4.0 TB')).toBeInTheDocument();
		expect(screen.getByText(/Disks 3\/4 OK/)).toHaveClass('warn-text');
		expect(screen.getByText(/41°C max/)).toBeInTheDocument();
		expect(screen.getByText('12%')).toBeInTheDocument();
		expect(screen.getByText('61%')).toBeInTheDocument();
		expect(screen.getByText(/↓ 1\.0 Mbps · ↑ 2\.0 Mbps/)).toBeInTheDocument();
		expect(screen.getByText('DS920+ · Up 12:34:56 · 45°C')).toBeInTheDocument();
	});

	it('omits the extra sections when DSM withholds them', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			host: 'syno.local',
			port: 5000,
			use_https: false,
			username: 'admin',
			has_password: true,
			volumes: [{ name: 'Volume 1', used_percent: 50, status: 'normal' }],
			cpu_percent: null,
			mem_percent: null,
			net_rx_bps: null,
			net_tx_bps: null,
			model: null,
			uptime: null,
		});

		render(SynologyTile, { props: { widgetId: 'synology', refreshIntervalSeconds: 60 } });

		await screen.findByText('Volume 1');
		expect(screen.queryByText(/Disks/)).not.toBeInTheDocument();
		expect(screen.queryByText('CPU')).not.toBeInTheDocument();
		expect(screen.queryByText(/Network/)).not.toBeInTheDocument();
	});
});
