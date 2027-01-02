<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import WeatherIcon from '#lib/components/WeatherIcon.svelte';
	import { _ } from 'svelte-i18n';

	interface WeatherSummary {
		location_name: string;
		temperature: number;
		condition: string;
		weather_code: number;
		is_day: boolean;
		high?: number | null;
		low?: number | null;
		hourly?: { time: string; temperature: number; weather_code: number }[];
	}

	function hourLabel(time: string): string {
		return new Date(time).toLocaleTimeString(undefined, { hour: 'numeric' });
	}

	function isDaytime(time: string): boolean {
		const hour = new Date(time).getHours();
		return hour >= 6 && hour < 19;
	}

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<WeatherSummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<WeatherSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);
</script>

<TileCard {widgetId}>
	{#if summary}
		<div class="location">{summary.location_name}</div>
		<div class="main">
			<div class="icon">
				<WeatherIcon code={summary.weather_code} isDay={summary.is_day} label={summary.condition} />
			</div>
			<div class="temp">{Math.round(summary.temperature)}°</div>
		</div>
		<div class="condition">
			{summary.condition}
			{#if summary.high != null && summary.low != null}
				<span class="high-low">
					· {$_('weather.tile.high_low', {
						values: { high: Math.round(summary.high), low: Math.round(summary.low) },
					})}
				</span>
			{/if}
		</div>
		{#if summary.hourly?.length}
			<ol class="hours tile-more-w">
				{#each summary.hourly as hour (hour.time)}
					<li>
						<span class="hour-label">{hourLabel(hour.time)}</span>
						<span class="hour-icon" aria-hidden="true">
							<WeatherIcon code={hour.weather_code} isDay={isDaytime(hour.time)} label="" />
						</span>
						<span class="hour-temp">{Math.round(hour.temperature)}°</span>
					</li>
				{/each}
			</ol>
		{/if}
	{:else}
		<div class="condition">{$_('weather.tile.loading')}</div>
	{/if}
</TileCard>

<style>
	.location {
		font-size: clamp(0.75rem, 8cqh, 0.9rem);
		color: var(--color-text-muted);
	}

	.main {
		display: flex;
		align-items: center;
		gap: 0.25em;
	}

	.icon {
		width: clamp(1.75rem, 22cqh, 4rem);
		height: clamp(1.75rem, 22cqh, 4rem);
		flex-shrink: 0;
	}

	.temp {
		font-size: clamp(1.75rem, 26cqh, 3.5rem);
		font-weight: 600;
		line-height: 1.1;
	}

	.condition {
		font-size: clamp(0.75rem, 8cqh, 1rem);
		color: var(--color-text-muted);
	}

	.high-low {
		white-space: nowrap;
	}

	.hours {
		list-style: none;
		margin: 0.5rem 0 0;
		padding: 0;
		display: flex;
		gap: 0.25rem;
		overflow: hidden;
	}

	.hours li {
		flex: 0 0 3rem;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 0.1rem;
		font-size: 0.75rem;
	}

	.hour-label {
		color: var(--color-text-muted);
		white-space: nowrap;
	}

	.hour-icon {
		width: 1.4rem;
		height: 1.4rem;
	}

	.hour-temp {
		font-weight: 600;
	}
</style>
