<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type SpaceWatchSummary, type SpaceWeatherSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import AsteroidRadar, { CLOSE_LD } from '#lib/components/space/AsteroidRadar.svelte';
	import { fetchFailure, summaryError, type TileErrorInfo } from '#lib/tileErrors.js';
	import { _, locale } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<SpaceWatchSummary | null>(null);
	let loadError = $state<TileErrorInfo | null>(null);
	const sourceError = $derived(summaryError(summary));
	const asteroids = $derived(summary?.asteroids ?? []);
	const weather = $derived(summary?.space_weather ?? null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<SpaceWatchSummary>(widgetId);
			loadError = null;
		} catch (err) {
			// keep showing the last known value on a failed poll
			if (!summary) loadError = fetchFailure(err);
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	function when(iso: string | null): string {
		if (!iso) return '';
		return new Date(iso).toLocaleString($locale ?? undefined, { weekday: 'short', hour: 'numeric' });
	}

	function kpLabel(w: SpaceWeatherSummary): string {
		if (w.g_scale) return $_('space_watch.tile.storm', { values: { scale: w.g_scale } });
		if (w.quiet) return $_('space_watch.tile.quiet');
		return w.max_kp != null ? `Kp ${w.max_kp.toFixed(0)}` : $_('space_watch.tile.active');
	}

	function kpTone(w: SpaceWeatherSummary): string {
		if (w.g_scale && w.g_scale >= 'G3') return 'severe';
		if (w.g_scale) return 'storm';
		return w.quiet ? 'quiet' : 'active';
	}
</script>

<TileCard {widgetId}>
	<div class="widget">
		<div class="header">
			<span class="title">{summary?.title || $_('space_watch.tile.title')}</span>
			{#if weather}
				<span class="kp {kpTone(weather)}" title={$_('space_watch.tile.kp_hint')}>{kpLabel(weather)}</span>
			{/if}
		</div>

		{#if summary && sourceError}
			<TileError error={sourceError} />
		{:else if !summary && loadError}
			<TileError error={loadError} />
		{:else if summary}
			<div class="body">
				{#if asteroids.length}
					<div class="radar-wrap tile-more-w">
						<AsteroidRadar {asteroids} />
					</div>
				{/if}
				<div class="list">
					{#if asteroids.length}
						<div class="list-heading">
							{$_('space_watch.tile.asteroids_heading', {
								values: { count: summary.asteroid_count ?? asteroids.length },
							})}
						</div>
						{#each asteroids.slice(0, 3) as asteroid, i (asteroid.id)}
							<div class="rock" class:tile-more-w={i > 0}>
								<span
									class="marker"
									class:hazardous={asteroid.hazardous}
									class:close={!asteroid.hazardous && asteroid.miss_lunar < CLOSE_LD}
								></span>
								<span class="name" title={asteroid.name}>{asteroid.name}</span>
								<span class="distance">{asteroid.miss_lunar.toFixed(1)} LD</span>
								<span class="when tile-more-w">{when(asteroid.close_approach_at)}</span>
							</div>
						{/each}
						{#if (summary.hazardous_count ?? 0) > 0}
							<div class="note hazard-note">
								{$_('space_watch.tile.hazardous_count', { values: { count: summary.hazardous_count } })}
							</div>
						{/if}
					{:else if summary.asteroids_error}
						<div class="note">{$_('space_watch.tile.asteroids_unavailable')}</div>
					{:else}
						<div class="note">{$_('space_watch.tile.no_asteroids')}</div>
					{/if}
				</div>
			</div>

			<div class="weather tile-more-h">
				{#if weather}
					<div class="stat">
						<span class="label">{$_('space_watch.tile.strongest_flare')}</span>
						<span class="value">{weather.strongest_flare?.class_type ?? '—'}</span>
					</div>
					<div class="stat">
						<span class="label">{$_('space_watch.tile.cmes')}</span>
						<span class="value">{weather.cme_count}</span>
					</div>
					<div class="stat">
						<span class="label">{$_('space_watch.tile.max_kp')}</span>
						<span class="value">{weather.max_kp != null ? weather.max_kp.toFixed(1) : '—'}</span>
					</div>
				{:else if summary.space_weather_error}
					<div class="note">{$_('space_watch.tile.weather_unavailable')}</div>
				{/if}
			</div>
		{:else}
			<div class="note">{$_('common.loading')}</div>
		{/if}
	</div>
</TileCard>

<style>
	.widget {
		display: flex;
		flex-direction: column;
		height: 100%;
		min-height: 0;
		gap: 0.4rem;
	}

	.header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
	}

	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.kp {
		flex-shrink: 0;
		font-size: 0.7rem;
		font-weight: 600;
		padding: 0.1rem 0.45rem;
		border-radius: 999px;
		border: 1px solid var(--color-border);
		color: var(--color-text-muted);
	}

	.kp.quiet {
		color: var(--color-success);
		border-color: var(--color-success);
	}

	.kp.storm {
		color: var(--color-warning);
		border-color: var(--color-warning);
	}

	.kp.severe {
		color: var(--color-error);
		border-color: var(--color-error);
	}

	.body {
		flex: 1;
		min-height: 0;
		display: flex;
		gap: 0.75rem;
	}

	.radar-wrap {
		flex: 0 0 45%;
		min-width: 0;
		min-height: 0;
	}

	.list {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
		gap: 0.3rem;
		overflow: hidden;
	}

	.list-heading {
		font-size: 0.75rem;
		color: var(--color-text-muted);
	}

	.rock {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		font-size: 0.9rem;
	}

	.marker {
		flex-shrink: 0;
		width: 0.5rem;
		height: 0.5rem;
		border-radius: 50%;
		background: var(--color-text-muted);
	}

	.marker.close {
		background: var(--color-warning);
	}

	.marker.hazardous {
		background: var(--color-error);
	}

	.name {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.distance {
		flex-shrink: 0;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}

	.when {
		flex-shrink: 0;
		font-size: 0.75rem;
		color: var(--color-text-muted);
	}

	.note {
		font-size: 0.8rem;
		color: var(--color-text-muted);
	}

	.hazard-note {
		color: var(--color-error);
	}

	.weather {
		flex-shrink: 0;
		display: flex;
		gap: 0.5rem;
		border-top: 1px solid var(--color-border);
		padding-top: 0.4rem;
	}

	.stat {
		flex: 1;
		display: flex;
		flex-direction: column;
		align-items: center;
	}

	.stat .label {
		font-size: 0.7rem;
		color: var(--color-text-muted);
		text-align: center;
	}

	.stat .value {
		font-size: 1rem;
		font-weight: 600;
	}
</style>
