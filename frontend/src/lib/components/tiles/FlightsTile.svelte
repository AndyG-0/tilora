<script lang="ts">
	import FlightDataCredit from '$lib/components/FlightDataCredit.svelte';
	import { pollWidget } from '$lib/polling';
	import { api } from '$lib/api';
	import { formatAircraftTooltip, formatAirlineTooltip } from '$lib/aircraftTypes';
	import TileCard from '$lib/components/TileCard.svelte';
	import LedText from '$lib/components/LedText.svelte';
	import AircraftIcon from '$lib/components/AircraftIcon.svelte';
	import TileError from '$lib/components/tiles/TileError.svelte';
	import { fetchFailure, summaryError, type TileErrorInfo } from '$lib/tileErrors';
	import { _ } from 'svelte-i18n';

	interface AirportRef {
		iata: string | null;
		icao: string;
		city: string | null;
	}

	interface FlightItem {
		hex?: string | null;
		callsign: string;
		airline_code: string | null;
		airline_name: string | null;
		aircraft_type: string | null;
		aircraft_name?: string | null;
		aircraft_kind: string | null;
		registration?: string | null;
		altitude_ft: number | null;
		distance_nm: number | null;
		origin: AirportRef | null;
		destination: AirportRef | null;
	}

	interface FlightsSummary {
		location_name: string;
		radius_nm: number;
		count: number;
		flights: FlightItem[];
		truncated: boolean;
		stale?: boolean;
		error?: string;
		error_code?: string;
	}

	const LED_COLOR = '#ff8a00';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<FlightsSummary | null>(null);
	let loadError = $state<TileErrorInfo | null>(null);
	const feedError = $derived(summaryError(summary));

	async function refresh() {
		try {
			summary = await api.widgetSummary<FlightsSummary>(widgetId);
			loadError = null;
		} catch (err) {
			// keep showing the last known value on a failed poll; only say
			// something when there's nothing to show at all
			if (!summary) loadError = fetchFailure(err);
		}
	}

	pollWidget(refresh, refreshIntervalSeconds * 1000);

	function airportCode(airport: AirportRef): string {
		return airport.iata ?? airport.icao;
	}
</script>

<TileCard {widgetId}>
	<div class="board">
		{#if summary}
			<div class="header">
				<LedText text={summary.location_name.toUpperCase()} color={LED_COLOR} weight={700} />
				{#if summary.count > 0 || !feedError}
					<span class="count">
						{summary.count > 0
							? $_('flights.tile.count', { values: { count: summary.count } })
							: $_('flights.tile.empty')}
					</span>
				{/if}
			</div>
			{#if summary.stale}
				<div class="stale-badge" title={feedError?.message ?? undefined}>{$_('flights.tile.stale_badge')}</div>
			{:else if feedError && summary.count === 0}
				<TileError error={feedError} />
			{/if}
			<ul class="rows">
				{#each summary.flights as flight (flight.hex ?? flight.callsign)}
					{@const airlineTitle = formatAirlineTooltip(flight)}
					{@const aircraftTitle = formatAircraftTooltip(
						flight,
						flight.aircraft_kind ? $_(`flights.aircraft_kind.${flight.aircraft_kind}`) : undefined,
					)}
					<li class="row">
						<span class="icon" title={aircraftTitle || undefined}>
							<AircraftIcon
								kind={flight.aircraft_kind}
								label={$_(`flights.aircraft_kind.${flight.aircraft_kind ?? 'unknown'}`)}
								color={LED_COLOR}
							/>
						</span>
						<div class="lines">
							<div class="line callsign" title={airlineTitle || undefined}>
								<LedText
									text={flight.callsign || flight.registration || flight.hex || '—'}
									color={LED_COLOR}
									weight={700}
								/>
								{#if flight.altitude_ft !== null}
									<span class="altitude-text">
										<LedText text={`${Math.round(flight.altitude_ft).toLocaleString()} FT`} color={LED_COLOR} />
									</span>
								{/if}
							</div>
							{#if flight.origin && flight.destination}
								<div class="line route">
									<LedText
										text={`${airportCode(flight.origin)} → ${airportCode(flight.destination)}`}
										color={LED_COLOR}
									/>
								</div>
							{/if}
						</div>
					</li>
				{/each}
			</ul>
			{#if summary.truncated}
				<div class="warning">
					{$_('flights.tile.truncated', { values: { shown: summary.flights.length, total: summary.count } })}
				</div>
			{/if}
			<div class="credit-row"><FlightDataCredit /></div>
		{:else if loadError}
			<TileError error={loadError} />
		{:else}
			<div class="count">{$_('flights.tile.loading')}</div>
		{/if}
	</div>
</TileCard>

<style>
	.credit-row {
		margin-top: auto;
		text-align: right;
		line-height: 1;
	}

	.board {
		margin: -1.25rem;
		padding: 1.25rem;
		width: calc(100% + 2.5rem);
		height: calc(100% + 2.5rem);
		background: #0a0a0a;
		box-sizing: border-box;
		overflow: hidden;
		display: flex;
		flex-direction: column;
	}

	.header {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 0.5rem;
		font-size: clamp(0.75rem, 8cqh, 0.9rem);
		flex-shrink: 0;
	}

	.header :global(.stack) {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.count {
		color: var(--color-text-muted);
		flex-shrink: 0;
	}

	.stale-badge {
		font-size: 0.7em;
		color: var(--color-text-muted);
		flex-shrink: 0;
	}

	.rows {
		list-style: none;
		margin: 0.5rem 0 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.5rem;
		flex: 1;
		min-height: 0;
		overflow-y: auto;
	}

	.rows::-webkit-scrollbar {
		width: 4px;
	}

	.rows::-webkit-scrollbar-thumb {
		background: var(--color-border);
		border-radius: 2px;
	}

	.row {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-shrink: 0;
	}

	.warning {
		flex-shrink: 0;
		margin-top: 0.35rem;
		font-size: 0.7em;
		color: var(--color-text-muted);
	}

	.icon {
		width: clamp(1.25rem, 12cqh, 1.75rem);
		height: clamp(1.25rem, 12cqh, 1.75rem);
		flex-shrink: 0;
	}

	.lines {
		display: flex;
		flex-direction: column;
		gap: 0.1rem;
		min-width: 0;
		flex: 1;
	}

	.line {
		font-size: clamp(0.75rem, 9cqh, 1rem);
	}

	.callsign {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 0.5rem;
	}

	.altitude-text {
		font-size: 0.8em;
		flex-shrink: 0;
	}

	.route {
		font-size: 0.75em;
		opacity: 0.85;
	}
</style>
