<script lang="ts">
	import FlightDataCredit from '#lib/components/FlightDataCredit.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { page } from '$app/state';
	import { api, type CityResult } from '#lib/api.js';
	import { airlineLogoSrc } from '#lib/airlineLogos.js';
	import { formatAircraftTooltip, formatAirlineTooltip, formatSpeedTooltip } from '#lib/aircraftTypes.js';
	import BoardText from '#lib/components/BoardText.svelte';
	import AircraftIcon from '#lib/components/AircraftIcon.svelte';
	import AircraftPhoto from '#lib/components/AircraftPhoto.svelte';
	import FlightsMap from '#lib/components/FlightsMap.svelte';
	import { _, locale } from 'svelte-i18n';
	import { get } from 'svelte/store';

	interface AirportRef {
		iata: string | null;
		icao: string;
		city: string | null;
		latitude: number | null;
		longitude: number | null;
	}

	interface FlightItem {
		hex?: string | null;
		callsign: string;
		airline_code: string | null;
		airline_name: string | null;
		aircraft_type: string | null;
		aircraft_name: string | null;
		aircraft_kind: string | null;
		registration: string | null;
		altitude_ft: number | null;
		speed_kts: number | null;
		distance_nm: number | null;
		heading: number | null;
		latitude: number | null;
		longitude: number | null;
		origin: AirportRef | null;
		destination: AirportRef | null;
		photo_thumbnail_url?: string | null;
		photo_url?: string | null;
		photo_photographer?: string | null;
		photo_link?: string | null;
	}

	const LED_COLOR = '#ff8a00';

	function airportCode(airport: AirportRef): string {
		return airport.iata ?? airport.icao;
	}

	function routeText(flight: FlightItem): string {
		if (flight.origin && flight.destination) {
			return `${airportCode(flight.origin)} → ${airportCode(flight.destination)}`;
		}
		// A recognized carrier with no route means we have a real flight but
		// couldn't get trustworthy route data; an unrecognized operator (tail
		// number, flight-school callsign) almost always means there's no
		// filed route to find anywhere -- most likely local/pattern traffic.
		return flight.airline_name
			? get(_)('flights.detail.route_unavailable')
			: get(_)('flights.detail.route_local_flight');
	}

	interface FlightsDetailData {
		location_name: string;
		latitude: number;
		longitude: number;
		radius_nm: number;
		speed_unit?: 'mph' | 'kmh';
		count: number;
		flights: FlightItem[];
		truncated: boolean;
		stale?: boolean;
		fetched_at?: string | null;
		error?: string;
		error_code?: string;
	}

	let { data: initialData }: { data: FlightsDetailData } = $props();

	// svelte-ignore state_referenced_locally -- seed local state from the
	// initial load once; subsequent updates come from selectCity/saveRadius/selectSpeedUnit.
	let flightsData = $state({ ...initialData, flights: initialData?.flights ?? [] });

	const feedError = $derived(summaryError(flightsData));

	let selectedCallsign = $state<string | null>(null);
	let rowElements = $state<Record<string, HTMLElement | null>>({});

	let editingLocation = $state(false);
	let query = $state('');
	let results = $state<CityResult[]>([]);
	let searching = $state(false);
	let saving = $state(false);
	let error = $state<string | null>(null);

	// svelte-ignore state_referenced_locally -- seed local state from the
	// initial load once.
	let radiusInput = $state(initialData.radius_nm);
	let savingRadius = $state(false);

	// svelte-ignore state_referenced_locally -- seed local state from the
	// initial load once.
	let speedUnit = $state<'mph' | 'kmh'>(initialData.speed_unit ?? 'mph');
	let savingSpeedUnit = $state(false);

	let searchTimeout: ReturnType<typeof setTimeout>;

	function onQueryInput() {
		clearTimeout(searchTimeout);
		const trimmed = query.trim();
		if (trimmed.length < 2) {
			results = [];
			searching = false;
			return;
		}
		searching = true;
		searchTimeout = setTimeout(async () => {
			try {
				results = await api.searchCities(trimmed);
				error = null;
			} catch {
				error = get(_)('flights.detail.search_failed');
			} finally {
				searching = false;
			}
		}, 300);
	}

	function cityLabel(city: CityResult): string {
		const region = city.admin1 ?? city.country ?? '';
		return region ? `${city.name}, ${region}` : city.name;
	}

	async function selectCity(city: CityResult) {
		saving = true;
		error = null;
		try {
			await api.updateWidgetSettings(page.params.id!, {
				latitude: city.latitude,
				longitude: city.longitude,
				location_name: cityLabel(city),
			});
			flightsData = await api.widgetDetail<FlightsDetailData>(page.params.id!);
			editingLocation = false;
			query = '';
			results = [];
		} catch {
			error = get(_)('flights.detail.update_failed');
		} finally {
			saving = false;
		}
	}

	async function saveRadius() {
		savingRadius = true;
		error = null;
		try {
			await api.updateWidgetSettings(page.params.id!, { radius_nm: radiusInput });
			flightsData = await api.widgetDetail<FlightsDetailData>(page.params.id!);
		} catch {
			error = get(_)('flights.detail.update_failed');
		} finally {
			savingRadius = false;
		}
	}

	async function selectSpeedUnit(unit: 'mph' | 'kmh') {
		if (speedUnit === unit || savingSpeedUnit) return;
		speedUnit = unit;
		savingSpeedUnit = true;
		error = null;
		try {
			await api.updateWidgetSettings(page.params.id!, { speed_unit: unit });
			flightsData = { ...flightsData, speed_unit: unit };
		} catch {
			error = get(_)('flights.detail.update_failed');
		} finally {
			savingSpeedUnit = false;
		}
	}

	function toggleSelectFlight(callsign: string) {
		selectedCallsign = selectedCallsign === callsign ? null : callsign;
	}

	$effect(() => {
		const cs = selectedCallsign;
		if (cs && rowElements[cs] && typeof rowElements[cs].scrollIntoView === 'function') {
			rowElements[cs].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
		}
	});
</script>

<div class="header">
	<h1>{flightsData.location_name}</h1>
	<button class="change-location" onclick={() => (editingLocation = !editingLocation)}>
		{editingLocation ? $_('flights.detail.cancel') : $_('flights.detail.change_location')}
	</button>
</div>

<FlightsMap data={flightsData} {selectedCallsign} onselectflight={(cs) => (selectedCallsign = cs)} />

{#if editingLocation}
	<div class="location-search">
		<input
			type="text"
			placeholder={$_('flights.detail.search_placeholder')}
			bind:value={query}
			oninput={onQueryInput}
		/>
		{#if searching}
			<p class="hint">{$_('flights.detail.searching')}</p>
		{:else if error}
			<p class="hint error">{error}</p>
		{:else if query.trim().length >= 2 && results.length === 0}
			<p class="hint">{$_('flights.detail.no_cities_found')}</p>
		{/if}
		{#if results.length > 0}
			<ul class="results">
				{#each results as city (city.latitude + ',' + city.longitude)}
					<li>
						<button disabled={saving} onclick={() => selectCity(city)}>
							{cityLabel(city)}
						</button>
					</li>
				{/each}
			</ul>
		{/if}
	</div>
{/if}

<div class="controls">
	<label class="setting-item radius">
		{$_('flights.detail.radius_label')}
		<input type="number" min="1" max="250" bind:value={radiusInput} disabled={savingRadius} onchange={saveRadius} />
	</label>
	<div class="setting-item speed-unit-control">
		<span>{$_('flights.detail.speed_unit_label')}</span>
		<div class="unit-toggle" role="group" aria-label={$_('flights.detail.speed_unit_label')}>
			<button
				type="button"
				class="unit-btn"
				class:active={speedUnit === 'mph'}
				disabled={savingSpeedUnit}
				onclick={() => selectSpeedUnit('mph')}
			>
				MPH
			</button>
			<button
				type="button"
				class="unit-btn"
				class:active={speedUnit === 'kmh'}
				disabled={savingSpeedUnit}
				onclick={() => selectSpeedUnit('kmh')}
			>
				KM/H
			</button>
		</div>
	</div>
</div>

{#if flightsData.stale && flightsData.fetched_at}
	<p class="stale-note">
		{$_('flights.detail.stale_notice', {
			values: { date: new Date(flightsData.fetched_at).toLocaleString(get(locale) ?? undefined) },
		})}
	</p>
{/if}

{#if flightsData.truncated}
	<p class="warning">
		{$_('flights.detail.truncated', { values: { shown: flightsData.flights?.length ?? 0, total: flightsData.count } })}
	</p>
{/if}

{#if (!flightsData.flights || flightsData.flights.length === 0) && feedError}
	<TileError error={feedError} />
{:else if !flightsData.flights || flightsData.flights.length === 0}
	<p class="empty">{$_('flights.detail.empty')}</p>
{:else}
	<div class="table">
		<div class="table-header">
			<span>{$_('flights.detail.column_flight')}</span>
			<span>{$_('flights.detail.column_type')}</span>
			<span>{$_('flights.detail.column_route')}</span>
			<span>{$_('flights.detail.column_altitude')}</span>
			<span>{$_('flights.detail.column_speed')}</span>
			<span>{$_('flights.detail.column_distance')}</span>
		</div>
		{#each flightsData.flights as flight (flight.hex ?? flight.callsign)}
			{@const isSelected = selectedCallsign === flight.callsign}
			{@const logo = airlineLogoSrc(flight.airline_code)}
			{@const airlineTitle = formatAirlineTooltip(flight)}
			{@const aircraftTitle = formatAircraftTooltip(
				flight,
				flight.aircraft_kind ? $_(`flights.aircraft_kind.${flight.aircraft_kind}`) : undefined,
				$_('flights.detail.tail_label'),
			)}
			{@const speedTitle = formatSpeedTooltip(flight.speed_kts, speedUnit)}
			<div
				class="table-row"
				class:selected={isSelected}
				onclick={() => toggleSelectFlight(flight.callsign)}
				onkeydown={(e) => {
					if (e.key === 'Enter' || e.key === ' ') {
						e.preventDefault();
						toggleSelectFlight(flight.callsign);
					}
				}}
				tabindex="0"
				role="button"
				aria-pressed={isSelected}
				bind:this={rowElements[flight.callsign]}
			>
				{#if airlineTitle}
					<span class="flight-cell hover-cell" aria-label={airlineTitle}>
						<span class="hover-underline">
							{#if logo}
								<img class="logo" src={logo} alt={flight.airline_name ?? flight.airline_code} />
							{:else if flight.airline_code}
								<span class="badge">{flight.airline_code}</span>
							{/if}
							<BoardText text={flight.callsign} color={LED_COLOR} weight={700} />
						</span>
						<div class="cell-popover" role="tooltip">{airlineTitle}</div>
					</span>
				{:else}
					<span class="flight-cell">
						{#if logo}
							<img class="logo" src={logo} alt={flight.airline_name ?? flight.airline_code} />
						{:else if flight.airline_code}
							<span class="badge">{flight.airline_code}</span>
						{/if}
						<BoardText text={flight.callsign} color={LED_COLOR} weight={700} />
					</span>
				{/if}
				{#if aircraftTitle}
					<span class="type-cell hover-cell" aria-label={aircraftTitle}>
						<span class="hover-underline">
							<span class="icon">
								<AircraftIcon
									kind={flight.aircraft_kind}
									label={$_(`flights.aircraft_kind.${flight.aircraft_kind ?? 'unknown'}`)}
									color={LED_COLOR}
								/>
							</span>
							<BoardText text={flight.aircraft_type ?? '—'} color={LED_COLOR} />
						</span>
						<div class="cell-popover aircraft-popover" role="tooltip">
							<div class="aircraft-popover-photo">
								<AircraftPhoto
									src={flight.photo_thumbnail_url}
									alt={flight.aircraft_name ?? flight.aircraft_type ?? flight.callsign}
									kind={flight.aircraft_kind}
									size="md"
									photographer={flight.photo_photographer}
									link={flight.photo_link}
								/>
							</div>
							<div class="aircraft-popover-text">{aircraftTitle}</div>
						</div>
					</span>
				{:else}
					<span class="type-cell">
						<span class="icon">
							<AircraftIcon
								kind={flight.aircraft_kind}
								label={$_(`flights.aircraft_kind.${flight.aircraft_kind ?? 'unknown'}`)}
								color={LED_COLOR}
							/>
						</span>
						<BoardText text={flight.aircraft_type ?? '—'} color={LED_COLOR} />
					</span>
				{/if}
				<span class="route-cell"><BoardText text={routeText(flight)} color={LED_COLOR} /></span>
				<span class="alt-cell">
					<BoardText
						text={flight.altitude_ft !== null ? `${Math.round(flight.altitude_ft).toLocaleString()} FT` : '—'}
						color={LED_COLOR}
					/>
				</span>
				{#if speedTitle}
					<span class="speed-cell hover-cell" aria-label={speedTitle}>
						<span class="hover-underline">
							<BoardText text={`${Math.round(flight.speed_kts ?? 0)} KTS`} color={LED_COLOR} />
						</span>
						<div class="cell-popover" role="tooltip">{speedTitle}</div>
					</span>
				{:else}
					<span class="speed-cell">
						<BoardText
							text={flight.speed_kts !== null ? `${Math.round(flight.speed_kts)} KTS` : '—'}
							color={LED_COLOR}
						/>
					</span>
				{/if}
				<span class="dist-cell">
					<BoardText
						text={flight.distance_nm !== null ? `${flight.distance_nm.toFixed(1)} NM` : '—'}
						color={LED_COLOR}
					/>
				</span>
			</div>
		{/each}
	</div>
{/if}

<p class="credit-row"><FlightDataCredit linked /></p>

<style>
	.credit-row {
		margin: 1rem 0 0;
	}

	.header {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 1rem;
	}

	.header h1 {
		margin: 0;
	}

	.change-location {
		background: none;
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.4rem 0.75rem;
		color: var(--color-accent);
		cursor: pointer;
	}

	.location-search {
		margin: 1rem 0;
	}

	.location-search input {
		width: 100%;
		max-width: 20rem;
		font: inherit;
		padding: 0.5rem 0.75rem;
		border-radius: 0.5rem;
		border: 1px solid var(--color-border);
		background: var(--color-surface);
		color: var(--color-text);
	}

	.hint {
		color: var(--color-text-muted);
		margin: 0.5rem 0 0;
	}

	.hint.error {
		color: var(--color-error);
	}

	.results {
		list-style: none;
		margin: 0.5rem 0 0;
		padding: 0;
		max-width: 20rem;
		display: flex;
		flex-direction: column;
		gap: 0.25rem;
	}

	.results button {
		width: 100%;
		text-align: left;
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.5rem 0.75rem;
		cursor: pointer;
	}

	.results button:active {
		background: var(--color-surface-hover);
	}

	.controls {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 1.5rem;
		margin-top: 1rem;
	}

	.setting-item {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		font-size: 0.9rem;
		color: var(--color-text-muted);
	}

	.radius input {
		width: 5rem;
		font: inherit;
		padding: 0.3rem 0.5rem;
		border-radius: 0.5rem;
		border: 1px solid var(--color-border);
		background: var(--color-surface);
		color: var(--color-text);
	}

	.unit-toggle {
		display: inline-flex;
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.15rem;
		gap: 0.15rem;
	}

	.unit-btn {
		background: none;
		border: none;
		border-radius: 0.35rem;
		padding: 0.2rem 0.55rem;
		font-size: 0.8rem;
		font-weight: 600;
		color: var(--color-text-muted);
		cursor: pointer;
		transition:
			background-color 0.15s ease,
			color 0.15s ease;
	}

	.unit-btn:hover:not(:disabled) {
		color: var(--color-text);
	}

	.unit-btn.active {
		background: var(--color-accent);
		color: #fff;
	}

	.unit-btn:disabled {
		opacity: 0.6;
		cursor: not-allowed;
	}

	.empty {
		color: var(--color-text-muted);
		margin-top: 2rem;
	}

	.warning {
		color: var(--color-text-muted);
		font-size: 0.85rem;
		margin: 1rem 0 0;
	}

	.stale-note {
		color: var(--color-text-muted);
		font-size: 0.85rem;
		margin: 1rem 0 0;
	}

	.table {
		margin-top: 1.5rem;
		display: flex;
		flex-direction: column;
		gap: 0.35rem;
	}

	.table-header,
	.table-row {
		display: grid;
		grid-template-columns: 2fr 1fr 1.4fr 1fr 1fr 1fr;
		gap: 0.75rem;
		align-items: center;
		padding: 0.5rem 0.75rem;
	}

	.table-header {
		font-size: 0.75rem;
		text-transform: uppercase;
		letter-spacing: 0.05em;
		color: var(--color-text-muted);
	}

	.table-row {
		background: #0a0a0a;
		border: 1px solid var(--color-border);
		border-radius: 0.75rem;
		cursor: pointer;
		outline: none;
		transition:
			border-color 0.15s ease,
			box-shadow 0.15s ease,
			background-color 0.15s ease;
	}

	.table-row:hover {
		border-color: rgba(255, 138, 0, 0.4);
		background: #121212;
	}

	.table-row:focus-visible {
		border-color: #ff8a00;
		box-shadow: 0 0 0 2px rgba(255, 138, 0, 0.3);
	}

	.table-row.selected {
		border-color: #ff8a00;
		background: rgba(255, 138, 0, 0.06);
		box-shadow:
			0 0 14px rgba(255, 138, 0, 0.25),
			inset 0 0 0 1px #ff8a00;
	}

	.route-cell,
	.alt-cell,
	.dist-cell {
		min-width: 0;
	}

	/* Phones: six columns don't fit, so each flight becomes a small card --
	   callsign + type, then the route, then altitude / speed / distance. */
	@media (max-width: 700px) {
		.table-header {
			display: none;
		}

		.table-row {
			grid-template-columns: repeat(3, minmax(0, 1fr));
			grid-template-areas:
				'flight flight type'
				'route route route'
				'alt speed dist';
			row-gap: 0.35rem;
			column-gap: 0.5rem;
		}

		.flight-cell {
			grid-area: flight;
		}

		.type-cell {
			grid-area: type;
			justify-self: end;
		}

		.route-cell {
			grid-area: route;
			font-size: 0.9em;
		}

		.alt-cell {
			grid-area: alt;
		}

		.speed-cell {
			grid-area: speed;
		}

		.dist-cell {
			grid-area: dist;
			text-align: right;
		}

		.alt-cell,
		.speed-cell,
		.dist-cell {
			font-size: 0.85em;
		}
	}

	.flight-cell {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		min-width: 0;
	}

	.type-cell {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		min-width: 0;
	}

	.type-cell .icon {
		width: 1.5rem;
		height: 1.5rem;
		flex-shrink: 0;
	}

	.speed-cell {
		display: inline-flex;
		align-items: center;
		min-width: 0;
	}

	.hover-cell {
		position: relative;
		outline: none;
	}

	.hover-underline {
		display: inline-flex;
		align-items: center;
		gap: inherit;
		min-width: 0;
	}

	.hover-cell .hover-underline {
		border-bottom: 1px dashed var(--color-text-muted);
		transition: border-color 0.15s ease;
	}

	.hover-cell:hover .hover-underline,
	.hover-cell:focus .hover-underline,
	.hover-cell:focus-within .hover-underline {
		border-color: var(--color-accent);
	}

	.cell-popover {
		position: absolute;
		top: calc(100% + 0.4rem);
		left: 0;
		z-index: 20;
		max-width: 18rem;
		width: max-content;
		background: var(--color-surface, #141414);
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.45rem 0.65rem;
		font-size: 0.8rem;
		font-weight: 400;
		line-height: 1.3;
		color: var(--color-text);
		text-transform: none;
		letter-spacing: normal;
		box-shadow: 0 6px 20px rgba(0, 0, 0, 0.4);
		opacity: 0;
		visibility: hidden;
		transform: translateY(4px);
		pointer-events: none;
		transition:
			opacity 0.15s ease,
			transform 0.15s ease,
			visibility 0.15s;
	}

	.aircraft-popover {
		display: flex;
		flex-direction: column;
		gap: 0.4rem;
		padding: 0.5rem;
		max-width: 16rem;
	}

	.aircraft-popover-photo {
		width: 100%;
		display: flex;
		justify-content: center;
	}

	.aircraft-popover-text {
		font-size: 0.78rem;
		line-height: 1.3;
	}

	.hover-cell:hover .cell-popover,
	.hover-cell:focus .cell-popover,
	.hover-cell:focus-within .cell-popover {
		opacity: 1;
		visibility: visible;
		transform: translateY(0);
		pointer-events: auto;
	}

	.logo {
		width: 1.75rem;
		height: auto;
		image-rendering: pixelated;
		flex-shrink: 0;
	}

	.badge {
		font-size: 0.7rem;
		font-weight: 700;
		background: var(--color-surface-hover);
		border-radius: 0.25rem;
		padding: 0.1em 0.35em;
		flex-shrink: 0;
	}
</style>
