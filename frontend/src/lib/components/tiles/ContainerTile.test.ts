import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { goto, widgetSummary } = vi.hoisted(() => ({ goto: vi.fn(), widgetSummary: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import ContainerTile from './ContainerTile.svelte';

describe('ContainerTile', () => {
	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading…')).toBeInTheDocument();
		expect(screen.getByText('Container')).toBeInTheDocument();
	});

	it('shows a not-connected state', async () => {
		widgetSummary.mockResolvedValue({
			engine: 'docker',
			connected: false,
			connection: 'tcp',
			socket_path: '/var/run/docker.sock',
			host: '',
			port: 2375,
			containers: [],
			running_count: 0,
			stopped_count: 0,
			total_count: 0,
		});

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not connected')).toBeInTheDocument();
	});

	it('renders the fetched summary with counts and containers, titled for the docker engine', async () => {
		widgetSummary.mockResolvedValue({
			engine: 'docker',
			connected: true,
			connection: 'socket',
			socket_path: '/var/run/docker.sock',
			host: '',
			port: 2375,
			containers: [
				{ name: 'web', state: 'running', status: 'Up 2 hours' },
				{ name: 'worker', state: 'exited', status: 'Exited (0) 3 days ago' },
			],
			running_count: 1,
			stopped_count: 1,
			total_count: 2,
		});

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Docker')).toBeInTheDocument();
		expect(screen.getByText('1 running')).toBeInTheDocument();
		expect(screen.getByText('1 stopped')).toBeInTheDocument();
		expect(screen.getByText('web')).toBeInTheDocument();
		expect(screen.getByText('worker')).toBeInTheDocument();
	});

	it('titles the tile for the podman engine', async () => {
		widgetSummary.mockResolvedValue({
			engine: 'podman',
			connected: true,
			connection: 'socket',
			socket_path: '/run/podman/podman.sock',
			host: '',
			port: 8080,
			containers: [],
			running_count: 0,
			stopped_count: 0,
			total_count: 0,
		});

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Podman')).toBeInTheDocument();
	});

	it('shows an error message when the plugin surfaces a fetch error', async () => {
		widgetSummary.mockResolvedValue({
			engine: 'docker',
			connected: true,
			connection: 'tcp',
			socket_path: '/var/run/docker.sock',
			host: 'docker.local',
			port: 2375,
			containers: [],
			running_count: 0,
			stopped_count: 0,
			total_count: 0,
			error: 'Could not reach the container API: connection refused',
		});

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Could not reach the container API: connection refused')).toBeInTheDocument();
	});

	it('shows each container status and image, and up to 12 rows for tall tiles', async () => {
		const containers = Array.from({ length: 14 }, (_, i) => ({
			name: `svc-${i}`,
			state: 'running',
			status: `Up ${i + 1} days (healthy)`,
			image: `img/svc-${i}:latest`,
		}));
		widgetSummary.mockResolvedValue({
			engine: 'docker',
			connected: true,
			connection: 'socket',
			socket_path: '/var/run/docker.sock',
			host: '',
			port: 2375,
			containers,
			running_count: 14,
			stopped_count: 0,
			total_count: 14,
		});

		render(ContainerTile, { props: { widgetId: 'container', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Up 1 days (healthy)')).toBeInTheDocument();
		expect(screen.getByText('img/svc-0:latest')).toBeInTheDocument();
		// rows past the compact five only show on tall tiles
		expect(screen.getByText('svc-5').closest('li')).toHaveClass('tile-more-h');
		expect(screen.getByText('svc-11')).toBeInTheDocument();
		expect(screen.queryByText('svc-12')).not.toBeInTheDocument();
	});
});
