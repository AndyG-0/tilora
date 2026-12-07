import { fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { locale, waitLocale } from 'svelte-i18n';

const { updateWidgetSettings, widgetDetail, searchCities } = vi.hoisted(() => ({
	updateWidgetSettings: vi.fn(),
	widgetDetail: vi.fn(),
	searchCities: vi.fn(),
}));

vi.mock('$app/state', () => ({
	page: { params: { id: 'flights-widget-1' } },
}));

vi.mock('#lib/api.js', () => ({
	api: {
		updateWidgetSettings,
		widgetDetail,
		searchCities,
	},
}));

import { user } from '#lib/stores/user.js';
import FlightsDetail from './FlightsDetail.svelte';

const SAMPLE_DATA = {
	location_name: 'Dallas / Fort Worth, TX',
	latitude: 32.8998,
	longitude: -97.0403,
	radius_nm: 25,
	speed_unit: 'mph' as const,
	count: 2,
	truncated: false,
	flights: [
		{
			hex: 'a835an',
			callsign: 'AAL100',
			airline_code: 'AAL',
			airline_name: 'American Airlines',
			aircraft_type: 'B789',
			aircraft_name: 'Boeing 787-9 Dreamliner',
			aircraft_kind: 'jet',
			registration: 'N835AN',
			altitude_ft: 34000,
			speed_kts: 480,
			distance_nm: 12.4,
			heading: 270,
			latitude: 32.9,
			longitude: -97.1,
			origin: { iata: 'DFW', icao: 'KDFW', city: 'Dallas-Fort Worth', latitude: 32.8998, longitude: -97.0403 },
			destination: { iata: 'LHR', icao: 'EGLL', city: 'London', latitude: 51.47, longitude: -0.4543 },
			photo_thumbnail_url: 'https://example.com/aal100.jpg',
			photo_photographer: 'John Doe',
		},
		{
			hex: 'a12345',
			callsign: 'N12345',
			airline_code: null,
			airline_name: null,
			aircraft_type: 'C172',
			aircraft_name: 'Cessna 172 Skyhawk',
			aircraft_kind: 'prop',
			registration: 'N12345',
			altitude_ft: 4500,
			speed_kts: 120,
			distance_nm: 5.2,
			heading: 180,
			latitude: 32.8,
			longitude: -97.0,
			origin: null,
			destination: null,
			photo_thumbnail_url: null,
		},
	],
};

describe('FlightsDetail', () => {
	beforeEach(() => {
		user.set({ id: 'admin-user', name: 'Admin', avatar: null, role: 'admin' });
	});

	afterEach(async () => {
		locale.set('en');
		await waitLocale();
		vi.clearAllMocks();
	});

	it('renders flights table with airline full name tooltip', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const flightCell = screen.getByText('AAL100', { selector: '.board-text' }).closest('.flight-cell');
		expect(flightCell?.querySelector('.cell-popover')).toHaveTextContent('American Airlines (AAL)');
	});

	it('renders speed tooltip converted to MPH when speed_unit is mph', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		// 480 kts * 1.15078 = 552 mph
		const speedCell = screen.getByText('480 KTS', { selector: '.board-text' }).closest('.speed-cell');
		expect(speedCell?.querySelector('.cell-popover')).toHaveTextContent('552 mph');
	});

	it('switches speed tooltip to KM/H and saves widget setting when toggled', async () => {
		updateWidgetSettings.mockResolvedValue({});

		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const kmhBtn = screen.getByRole('button', { name: 'KM/H' });
		expect(kmhBtn).not.toHaveClass('active');

		await fireEvent.click(kmhBtn);

		expect(updateWidgetSettings).toHaveBeenCalledWith('flights-widget-1', { speed_unit: 'kmh' });
		expect(kmhBtn).toHaveClass('active');

		// 480 kts * 1.852 = 889 km/h
		const speedCell = screen.getByText('480 KTS', { selector: '.board-text' }).closest('.speed-cell');
		expect(speedCell?.querySelector('.cell-popover')).toHaveTextContent('889 km/h');
	});

	it('renders aircraft details tooltip with model name, code, and tail registration', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const typeCell = screen.getByText('B789', { selector: '.board-text' }).closest('.type-cell');
		expect(typeCell?.querySelector('.cell-popover')).toHaveTextContent('Boeing 787-9 Dreamliner (B789) · Tail: N835AN');

		const propTypeCell = screen.getByText('C172', { selector: '.board-text' }).closest('.type-cell');
		expect(propTypeCell?.querySelector('.cell-popover')).toHaveTextContent('Cessna 172 Skyhawk (C172) · Tail: N12345');
	});

	it('handles unmapped aircraft types and displays category fallback', async () => {
		const customData = {
			...SAMPLE_DATA,
			flights: [
				{
					callsign: 'TEST99',
					airline_code: 'XYZ',
					airline_name: null,
					aircraft_type: 'UNKN',
					aircraft_name: null,
					aircraft_kind: 'jet',
					registration: null,
					altitude_ft: 20000,
					speed_kts: null,
					distance_nm: 8.0,
					heading: null,
					latitude: null,
					longitude: null,
					origin: null,
					destination: null,
				},
			],
		};

		render(FlightsDetail, { props: { data: customData } });

		const flightCell = screen.getByText('TEST99', { selector: '.board-text' }).closest('.flight-cell');
		expect(flightCell?.querySelector('.cell-popover')).toHaveTextContent('XYZ');

		const typeCell = screen.getByText('UNKN', { selector: '.board-text' }).closest('.type-cell');
		expect(typeCell?.querySelector('.cell-popover')).toHaveTextContent('UNKN (Jet)');

		const row = screen.getByText('TEST99', { selector: '.board-text' }).closest('.table-row');
		const speedCell = row?.querySelector('.speed-cell');
		expect(speedCell?.querySelector('.cell-popover')).toBeNull();
	});

	it('toggles selection when a flight row is clicked', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const row = screen.getByText('AAL100', { selector: '.board-text' }).closest('.table-row');
		expect(row).not.toHaveClass('selected');
		expect(row).toHaveAttribute('aria-pressed', 'false');

		await fireEvent.click(row!);
		expect(row).toHaveClass('selected');
		expect(row).toHaveAttribute('aria-pressed', 'true');

		await fireEvent.click(row!);
		expect(row).not.toHaveClass('selected');
		expect(row).toHaveAttribute('aria-pressed', 'false');
	});

	it('switches flight selection when clicking on the flight number cell or another flight', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const aalCallsign = screen.getByText('AAL100', { selector: '.board-text' });
		const aalRow = aalCallsign.closest('.table-row');
		const n12345Callsign = screen.getByText('N12345', { selector: '.board-text' });
		const n12345Row = n12345Callsign.closest('.table-row');

		expect(aalRow).not.toHaveClass('selected');
		expect(n12345Row).not.toHaveClass('selected');

		// Click directly on the flight number in the first column
		await fireEvent.click(aalCallsign);
		expect(aalRow).toHaveClass('selected');
		expect(n12345Row).not.toHaveClass('selected');

		// Click on the other aircraft's flight number to switch selection
		await fireEvent.click(n12345Callsign);
		expect(aalRow).not.toHaveClass('selected');
		expect(n12345Row).toHaveClass('selected');
	});

	it('labels a route-less flight as "Local flight" when the operator is unrecognized', async () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		const row = screen.getByText('N12345', { selector: '.board-text' }).closest('.table-row');
		expect(row).toHaveTextContent('Local flight');
	});

	it('labels a route-less flight as "Route unavailable" when it belongs to a recognized airline', async () => {
		const customData = {
			...SAMPLE_DATA,
			flights: [
				{
					...SAMPLE_DATA.flights[0],
					callsign: 'AAL200',
					origin: null,
					destination: null,
				},
			],
		};

		render(FlightsDetail, { props: { data: customData } });

		const row = screen.getByText('AAL200', { selector: '.board-text' }).closest('.table-row');
		expect(row).toHaveTextContent('Route unavailable');
	});

	it('shows edit controls for non-admin members', () => {
		user.set({ id: 'member-user', name: 'Member', avatar: null, role: 'member' });
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		expect(screen.getByText('Change location')).toBeInTheDocument();
		expect(screen.getByLabelText('Search radius (nm)')).toBeInTheDocument();
	});

	it('shows a truncation warning when more flights are nearby than shown', () => {
		const truncatedData = { ...SAMPLE_DATA, count: 150, truncated: true };
		render(FlightsDetail, { props: { data: truncatedData } });

		expect(screen.getByText('Showing the nearest 2 of 150 flights nearby.')).toBeInTheDocument();
	});

	it('omits the truncation warning when all nearby flights are shown', () => {
		render(FlightsDetail, { props: { data: SAMPLE_DATA } });

		expect(screen.queryByText(/Showing the nearest/)).not.toBeInTheDocument();
	});

	it('shows a stale notice when the data falls back to a cached fetch', () => {
		const staleData = { ...SAMPLE_DATA, stale: true, fetched_at: '2026-08-24T12:00:00Z' };
		render(FlightsDetail, { props: { data: staleData } });

		expect(screen.getByText(/Couldn't refresh flights/)).toBeInTheDocument();
	});

	it('omits the stale notice when the data is fresh', () => {
		const freshData = { ...SAMPLE_DATA, stale: false, fetched_at: '2026-08-24T12:00:00Z' };
		render(FlightsDetail, { props: { data: freshData } });

		expect(screen.queryByText(/Couldn't refresh flights/)).not.toBeInTheDocument();
	});
});
