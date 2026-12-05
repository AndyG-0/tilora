import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { widgetSummary } = vi.hoisted(() => ({ widgetSummary: vi.fn() }));
vi.mock('$lib/api', () => ({ api: { widgetSummary } }));

import ArtificialAnalysisTile from './ArtificialAnalysisTile.svelte';

const props = { widgetId: 'artificial_analysis', refreshIntervalSeconds: 3600 };

function model(id: string, intelligence: number) {
	return {
		id,
		name: id.toUpperCase(),
		creator: null,
		intelligence_index: intelligence,
		blended_price_per_1m: null,
		output_tokens_per_second: null,
	};
}

describe('ArtificialAnalysisTile', () => {
	it('ranks models by the intelligence index', async () => {
		widgetSummary.mockResolvedValue({ category: 'intelligence', models: [model('a', 70.2), model('b', 65)] });

		render(ArtificialAnalysisTile, { props });

		expect(await screen.findByText('A')).toBeInTheDocument();
		expect(screen.getByText('70.2')).toBeInTheDocument();
	});

	it('explains an auth failure instead of "No data yet"', async () => {
		widgetSummary.mockResolvedValue({
			category: 'intelligence',
			models: [],
			error: 'Artificial Analysis rejected the API key',
			error_code: 'auth',
		});

		render(ArtificialAnalysisTile, { props });

		expect(await screen.findByText('Artificial Analysis rejected the API key')).toBeInTheDocument();
		expect(screen.getByText(/Sign-in or API key rejected/)).toBeInTheDocument();
		expect(screen.queryByText('No data yet.')).not.toBeInTheDocument();
	});

	it('shows a load error when the first fetch fails', async () => {
		widgetSummary.mockRejectedValue(Object.assign(new Error('Internal Server Error'), { status: 500 }));

		render(ArtificialAnalysisTile, { props });

		expect(await screen.findByText(/Couldn't load this tile/)).toBeInTheDocument();
		expect(screen.getByText('HTTP 500: Internal Server Error')).toBeInTheDocument();
	});
});
