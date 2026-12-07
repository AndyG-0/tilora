import { render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { locale, waitLocale } from 'svelte-i18n';

const { goto, widgetSummary } = vi.hoisted(() => ({ goto: vi.fn(), widgetSummary: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import FlightsTile from './FlightsTile.svelte';

describe('FlightsTile', () => {
	afterEach(async () => {
		locale.set('en');
		await waitLocale();
	});

	it('translates static text when the locale changes', async () => {
		locale.set('es');
		await waitLocale();
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Cargando vuelos…')).toBeInTheDocument();
	});

	it('shows a loading state before the summary resolves', () => {
		widgetSummary.mockReturnValue(new Promise(() => {})); // never resolves

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(screen.getByText('Loading flights…')).toBeInTheDocument();
	});

	it('renders the fetched summary', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 1,
			truncated: false,
			flights: [
				{
					callsign: 'UAL123',
					airline_code: 'UAL',
					airline_name: 'United Airlines',
					aircraft_type: 'B738',
					aircraft_kind: 'jet',
					altitude_ft: 35000,
					distance_nm: 4.2,
					origin: { iata: null, icao: 'KABQ', city: 'Albuquerque' },
					destination: { iata: null, icao: 'KHOU', city: 'Houston' },
				},
			],
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('FORT WORTH, TX', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('1 nearby')).toBeInTheDocument();
		expect(screen.getByText('UAL123', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('35,000 FT', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('KABQ → KHOU', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByRole('img', { name: 'Jet' })).toBeInTheDocument();
	});

	it('omits the route line when the flight has no known route', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 1,
			truncated: false,
			flights: [
				{
					callsign: 'N126JH',
					airline_code: null,
					airline_name: null,
					aircraft_type: 'C172',
					aircraft_kind: 'prop',
					altitude_ft: 4500,
					distance_nm: 2.1,
					origin: null,
					destination: null,
				},
			],
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('N126JH', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.queryByText('→', { exact: false })).not.toBeInTheDocument();
	});

	it('shows the empty state when no flights are nearby', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 0,
			truncated: false,
			flights: [],
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('No aircraft nearby')).toBeInTheDocument();
	});

	it('keeps the last known value when a later poll fails', async () => {
		vi.useFakeTimers();
		try {
			widgetSummary.mockResolvedValueOnce({
				location_name: 'Fort Worth, TX',
				radius_nm: 15,
				count: 0,
				truncated: false,
				flights: [],
			});
			render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });
			await vi.advanceTimersByTimeAsync(0); // flush the initial refresh() from onMount
			expect(screen.getByText('FORT WORTH, TX', { selector: '.board-text' })).toBeInTheDocument();

			widgetSummary.mockRejectedValueOnce(new Error('network error'));
			await vi.advanceTimersByTimeAsync(60_000);

			expect(screen.getByText('FORT WORTH, TX', { selector: '.board-text' })).toBeInTheDocument();
		} finally {
			vi.useRealTimers();
		}
	});

	it('renders multiple aircraft that lack commercial callsigns without key collision', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 2,
			truncated: false,
			flights: [
				{
					hex: 'a00001',
					callsign: 'N100AA',
					registration: 'N100AA',
					airline_code: null,
					airline_name: null,
					aircraft_type: 'C172',
					aircraft_kind: 'prop',
					altitude_ft: 3500,
					distance_nm: 2.1,
					origin: null,
					destination: null,
				},
				{
					hex: 'a00002',
					callsign: 'A00002',
					registration: null,
					airline_code: null,
					airline_name: null,
					aircraft_type: 'PA28',
					aircraft_kind: 'prop',
					altitude_ft: 4500,
					distance_nm: 3.8,
					origin: null,
					destination: null,
				},
			],
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('N100AA', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('A00002', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('3,500 FT', { selector: '.board-text' })).toBeInTheDocument();
		expect(screen.getByText('4,500 FT', { selector: '.board-text' })).toBeInTheDocument();
	});

	it('renders more than three flights when the backend sends more', async () => {
		const flights = Array.from({ length: 5 }, (_, i) => ({
			hex: `a0000${i}`,
			callsign: `FLT${i}`,
			airline_code: null,
			airline_name: null,
			aircraft_type: 'C172',
			aircraft_kind: 'prop',
			altitude_ft: 3000 + i * 100,
			distance_nm: i + 1,
			origin: null,
			destination: null,
		}));
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 5,
			truncated: false,
			flights,
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		for (const flight of flights) {
			expect(await screen.findByText(flight.callsign, { selector: '.board-text' })).toBeInTheDocument();
		}
	});

	it('shows a truncation warning when more flights are nearby than shown', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 150,
			truncated: true,
			flights: [
				{
					callsign: 'UAL123',
					airline_code: 'UAL',
					airline_name: 'United Airlines',
					aircraft_type: 'B738',
					aircraft_kind: 'jet',
					altitude_ft: 35000,
					distance_nm: 4.2,
					origin: null,
					destination: null,
				},
			],
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Showing 1 of 150')).toBeInTheDocument();
	});

	it('shows a stale badge when the summary falls back to cached data', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 0,
			truncated: false,
			flights: [],
			stale: true,
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Cached')).toBeInTheDocument();
	});

	it('omits the stale badge when the summary is fresh', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 0,
			truncated: false,
			flights: [],
			stale: false,
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		await screen.findByText('No aircraft nearby');
		expect(screen.queryByText('Cached')).not.toBeInTheDocument();
	});

	it('explains a rate-limited feed instead of "No aircraft nearby"', async () => {
		widgetSummary.mockResolvedValue({
			location_name: 'Fort Worth, TX',
			radius_nm: 15,
			count: 0,
			truncated: false,
			flights: [],
			error: 'Rate limited by adsb.lol, retrying in 5 min',
			error_code: 'rate_limited',
		});

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Rate limited by adsb.lol, retrying in 5 min')).toBeInTheDocument();
		expect(screen.getByText(/Rate limited by the service/)).toBeInTheDocument();
		expect(screen.queryByText('No aircraft nearby')).not.toBeInTheDocument();
	});

	it('shows a load error instead of loading forever when the first fetch fails', async () => {
		widgetSummary.mockRejectedValue(new TypeError('Failed to fetch'));

		render(FlightsTile, { props: { widgetId: 'flights', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Failed to fetch')).toBeInTheDocument();
		expect(screen.queryByText(/Loading/)).not.toBeInTheDocument();
	});
});
