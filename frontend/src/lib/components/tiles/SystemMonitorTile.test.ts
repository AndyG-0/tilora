import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { goto, widgetSummary } = vi.hoisted(() => ({ goto: vi.fn(), widgetSummary: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import SystemMonitorTile from './SystemMonitorTile.svelte';

describe('SystemMonitorTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(SystemMonitorTile, { props: { widgetId: 'system-monitor', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading system stats…')).toBeInTheDocument();
	});

	it('renders the fetched summary', async () => {
		widgetSummary.mockResolvedValue({
			hostname: 'dashboard-host',
			cpu_percent: 12.5,
			memory_percent: 42.3,
			disk_percent: 55.0,
		});

		render(SystemMonitorTile, { props: { widgetId: 'system-monitor', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('dashboard-host')).toBeInTheDocument();
		expect(screen.getByText('13%')).toBeInTheDocument();
		expect(screen.getByText('42%')).toBeInTheDocument();
		expect(screen.getByText('55%')).toBeInTheDocument();
	});

	it('shows used/total sizes and a load/uptime footer when available', async () => {
		widgetSummary.mockResolvedValue({
			hostname: 'dashboard-host',
			cpu_percent: 12.5,
			memory_percent: 42,
			disk_percent: 55,
			cpu_count: 8,
			memory_used_gb: 6.7,
			memory_total_gb: 16,
			disk_used_gb: 100,
			disk_total_gb: 200,
			uptime_seconds: 3720,
			load_1m: 0.5,
		});

		render(SystemMonitorTile, { props: { widgetId: 'system_monitor', refreshIntervalSeconds: 10 } });

		expect(await screen.findByText('6.7 / 16 GB')).toBeInTheDocument();
		expect(screen.getByText('100 / 200 GB')).toBeInTheDocument();
		expect(screen.getByText('Load 0.50 · 8 cores · Up 1h 2m')).toBeInTheDocument();
	});
});
